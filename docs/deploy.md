# Deploying the demo: Cloud Run, Supabase and Vercel

The hosted setup (decision 0024): the API runs on Google Cloud Run (2 CPUs, 4 GB, one instance at
most, asleep when nobody uses it), the database on Supabase's free PostgreSQL, the frontend on
Vercel, and predicted fields and uploads in a Cloud Storage bucket mounted into the API at
`/data`. The first deploy starts private: OpenFOAM and guests are off in
`deploy/cloudrun.env.yaml` (`OPENFOAM_ENABLED=false`, `GUEST_ENABLED=false`). Step 9 turns on
OpenFOAM runs as a Cloud Run job, and step 10 opens the demo to guests once the limits and cost
tracking (Costs) are in place.

Commands run in a terminal on a computer with the Google Cloud CLI. The region is Europe;
change `REGION` and pick the matching Supabase region to host elsewhere. Passwords, keys and the
database string go only into Secret Manager, entered at hidden prompts.

## 0. Tools

```bash
brew install --cask google-cloud-sdk     # or https://cloud.google.com/sdk/docs/install
gcloud auth login
```

## 1. Google Cloud project

Project ids are global, so `aero-lab-demo` may be taken: add a suffix if `create` refuses it.

```bash
export PROJECT=aero-lab-demo REGION=europe-west1
gcloud projects create "$PROJECT"
gcloud config set project "$PROJECT"
gcloud billing accounts list
```

`read` waits for input on the next line: run it, then paste the `ACCOUNT_ID` from the list
(like `012345-6789AB-CDEF01`) and press Enter.

```bash
read -r BILLING
gcloud billing projects link "$PROJECT" --billing-account="$BILLING"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com secretmanager.googleapis.com storage.googleapis.com
```

Budget with a spend cap: Google Cloud console > Billing > Budgets & alerts > Create budget,
scoped to this project and to the **Cloud Run** service, monthly, amount $5, and turn on the
spend cap. When the month's spend reaches it, new Cloud Run usage in the project is paused
until the 1st (or until the cap is lifted on the budget page; recovery takes up to an hour);
requests already running finish. Caveats from Google's page
(https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps):

- Spend is counted at list price before free tiers and credits, and reported with a delay of
  up to a day, so the cap can trigger while the actual bill is still near zero, and some spend
  past it is possible.
- One service per cap. It covers the API service; OpenFOAM jobs use the same Cloud Run API but
  the page doesn't say whether jobs are included, so the app's own run limits stay the guard
  there. Cloud Build, Artifact Registry and the storage bucket are not capped (cents a month).
- A budget can't be edited while its cap is enforced, and an alerts-only budget can't be turned
  into a capped one: create a new budget instead.

The app adds its own limits: `MONTHLY_BUDGET_USD` (estimated spend, below), the daily limits,
the one-instance cap, and the OpenAI project's hard spend limit.

## 2. Storage bucket and the service's identity

```bash
export BUCKET="$PROJECT-data" SA="aero-api@$PROJECT.iam.gserviceaccount.com"
gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access
gcloud iam service-accounts create aero-api --display-name="aero-lab-agent API"
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$SA" --role=roles/storage.objectUser
```

## 3. Supabase database

1. supabase.com > New project. Region: **West EU (Ireland)** (next to `europe-west1`). Let it
   generate the database password and keep it in a password manager.
2. When the project is up: **Connect** > **Session pooler** > copy the URI. Cloud Run can't reach
   the direct connection (IPv6 only); the session pooler works over IPv4. Put the password into
   the URI where it says so; if the password has characters like `@` `:` `/` `%`, URL-encode
   them. The app accepts the URI as Supabase shows it (`postgresql://...`).

## 4. Secrets

Each `read -rs` waits for a hidden paste, then Enter.

```bash
openssl rand -hex 32 | tr -d '\n' | gcloud secrets create aero-jwt-secret --data-file=-
read -rs V && printf '%s' "$V" | gcloud secrets create aero-database-url --data-file=-; unset V
read -rs V && printf '%s' "$V" | gcloud secrets create aero-openai-key --data-file=-; unset V
for s in aero-jwt-secret aero-database-url aero-openai-key; do
  gcloud secrets add-iam-policy-binding "$s" \
    --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
done
```

The OpenAI key should belong to an OpenAI project used only by this demo, with a hard monthly
spend limit (platform.openai.com > the project > Limits).

## 5. Deploy the API

Cloud Build builds `backend/Dockerfile` (which downloads the GNN from Hugging Face), and Cloud
Run starts it; the container applies database migrations on start. Answer `Y` when asked to
create the Artifact Registry repository.

```bash
cd backend
gcloud run deploy aero-api --source . --region "$REGION" \
  --service-account "$SA" --allow-unauthenticated \
  --cpu 2 --memory 4Gi --concurrency 8 --max-instances 1 --timeout 300 --cpu-boost \
  --execution-environment gen2 \
  --env-vars-file ../deploy/cloudrun.env.yaml \
  --set-secrets DATABASE_URL=aero-database-url:latest,JWT_SECRET_KEY=aero-jwt-secret:latest,OPENAI_API_KEY=aero-openai-key:latest \
  --add-volume name=data,type=cloud-storage,bucket="$BUCKET" \
  --add-volume-mount volume=data,mount-path=/data
export API=$(gcloud run services describe aero-api --region "$REGION" --format 'value(status.url)')
curl "$API/health"        # {"status":"ok","predictor":"gnn","database":"ok"}
```

If the build stops with a permission error on a new project, give Cloud Build's account the
builder role and deploy again:

```bash
NUMBER=$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$NUMBER-compute@developer.gserviceaccount.com" --role=roles/run.builder
```

## Updating

After a change is merged, ship it with the short form, from `backend/`. It keeps the service's
settings, secrets and bucket mount; only the code changes:

```bash
cd backend
gcloud run deploy aero-api --source . --region "$REGION"
```

Don't run step 5's full command again on a live service: `--env-vars-file` replaces every
environment variable, which drops `CORS_ORIGINS` (step 7) and any other value set since, and
sign-in from the Vercel address then fails. Change single settings with
`gcloud run services update aero-api --region "$REGION" --update-env-vars NAME=VALUE`. A merge
that changes only `frontend/` needs no API deploy; Vercel builds the frontend on every push to
`main`.
A change to the solver worker (`app/worker.py`, `app/cfd/`) also needs the worker image
rebuilt and the job updated (step 9).

## 6. The admin account

Sign-up is closed, so the first account is made from a clone of the repo, against the hosted
database (migrations have run by now). The script asks for the password; the database string is
pasted at a hidden prompt.

```bash
cd backend
read -r ADMIN                                       # the admin's account name
read -rs DATABASE_URL && export DATABASE_URL
uv run python scripts/create_user.py "$ADMIN" --admin
unset DATABASE_URL
```

Further accounts: sign in as admin > account menu > Users > Add.

## 7. Frontend on Vercel

1. vercel.com > Add New > Project > import the `aero-lab-agent` repository.
2. Root Directory: `frontend`. Framework preset: Vite (build `npm run build`, output `dist`).
3. Environment variable `VITE_API_BASE_URL` = the value of `$API` (no trailing slash). Deploy.
4. Allow the Vercel address to call the API (use the production domain Vercel shows):

```bash
read -r FRONTEND        # the production address Vercel shows, e.g. https://aero-lab-agent.vercel.app
gcloud run services update aero-api --region "$REGION" --update-env-vars CORS_ORIGINS="$FRONTEND"
```

`frontend/vercel.json` sends every page path to the app, so reloading `/studio` works.

5. Visitor count (optional): the project > Analytics > Enable, then redeploy the frontend. Page
   views and visitors appear under Analytics after the first visits (decision 0031).

## 8. Keep the database awake

Supabase's free plan pauses a project after a week without activity.
`.github/workflows/keepalive.yml` calls `/health` (one database query) every three days. On
GitHub: the repository > Settings > Secrets and variables > Actions > Variables > New variable
`DEMO_API_URL` = the value of `$API`. Run it once from the Actions tab to check.

## 9. OpenFOAM runs (Cloud Run job)

The solver worker runs as a Cloud Run job (decision 0026). Queueing a run makes the API start
one execution; the execution solves what is queued, then exits, so nothing is billed while no
run is waiting. A run takes about 3 to 10 minutes on 4 vCPU, roughly $0.02 to $0.05 at list
price; the first 240,000 vCPU-seconds of jobs each month are free (about 16 hours of runs).

Open a new terminal or set the variables again first:

```bash
export PROJECT=aero-lab-demo REGION=europe-west1
export BUCKET="$PROJECT-data" SA="aero-api@$PROJECT.iam.gserviceaccount.com"
export IMAGE="$REGION-docker.pkg.dev/$PROJECT/cloud-run-source-deploy/aero-worker"
```

Build the worker image (OpenFOAM plus the app, `backend/Dockerfile.worker`; about 10 minutes
the first time). `cloud-run-source-deploy` is the registry step 5 created.

```bash
cd backend
gcloud builds submit --config ../deploy/cloudbuild.worker.yaml --substitutions _IMAGE="$IMAGE"
```

Create the job and let the API's service account start it:

```bash
gcloud run jobs deploy aero-openfoam --image "$IMAGE" --region "$REGION" \
  --service-account "$SA" --cpu 4 --memory 8Gi --task-timeout 1h --max-retries 0 \
  --env-vars-file ../deploy/openfoam-job.env.yaml \
  --set-secrets DATABASE_URL=aero-database-url:latest,JWT_SECRET_KEY=aero-jwt-secret:latest \
  --add-volume name=data,type=cloud-storage,bucket="$BUCKET" \
  --add-volume-mount volume=data,mount-path=/data
gcloud run jobs add-iam-policy-binding aero-openfoam --region "$REGION" \
  --member="serviceAccount:$SA" --role=roles/run.invoker
```

Check that it starts and finds the queue empty (the log ends with `queue empty: worker exits`):

```bash
gcloud run jobs execute aero-openfoam --region "$REGION" --wait
gcloud beta run jobs logs read aero-openfoam --region "$REGION" --limit 20
```

Then ship the API version that starts the job, and turn runs on:

```bash
gcloud run deploy aero-api --source . --region "$REGION"
gcloud run services update aero-api --region "$REGION" --update-env-vars \
  OPENFOAM_ENABLED=true,OPENFOAM_JOB="projects/$PROJECT/locations/$REGION/jobs/aero-openfoam"
```

Try it: sign in as admin, run a case, press Verify with OpenFOAM. The run shows "queued" for
about a minute while the job starts, then its residuals. Each execution appears under Cloud Run >
Jobs > aero-openfoam in the console.

- `--max-retries 0`: a failed run is reported as failed, not run again at a cost. A run cut off
  by the one-hour timeout is picked up again by the next execution (at most three tries).
- The job's disk lives in its memory and is gone when it exits; an unsettled run is saved to
  `cfd-kept/` on the bucket as one archive, so Continue still works.
- Several runs queued close together get one execution each and are solved side by side.
- After a worker code change, build the image again and point the job at it:
  `gcloud run jobs update aero-openfoam --image "$IMAGE" --region "$REGION"`.
- To stop runs: `gcloud run services update aero-api --region "$REGION"
  --update-env-vars OPENFOAM_ENABLED=false`.

## 10. Opening to guests

Guests get the surrogate and the agent with daily limits (decision 0023); they can't start
OpenFOAM runs, upload files or see anyone else's studies. Do these in order, with the
variables from step 9 set and
`export API=$(gcloud run services describe aero-api --region "$REGION" --format 'value(status.url)')`.

**Visitor addresses.** The per-address limits need `FORWARDED_HOPS=1` to pick the visitor's
address rather than Google's front end. Signed in as admin, send one chat message from a
computer on Wi-Fi and one from a phone on mobile data, then in Supabase > SQL editor:

```sql
select role, ip_hash, create_time from usage_events where kind = 'chat' order by id desc limit 4;
```

Two different `ip_hash` values: correct. The same value for both: every visitor would share one
address and its limits; stop here.

**Guests on, bot check off, and the test script.** A script can't pass the bot check, so test
first without it (minutes; the 300-messages-a-day pool still applies):

```bash
gcloud run services update aero-api --region "$REGION" \
  --update-env-vars GUEST_ENABLED=true,LIMIT_CONTACT="message me on LinkedIn"
cd backend
uv run python scripts/smoke_demo.py --api "$API"
```

It starts two guest sessions and checks that guest B can't read or change guest A's study,
case, fields, CFD run or messages, and that a guest can't start OpenFOAM, upload, open Costs or
manage users, and that sign-up is closed. Then it signs in as admin (asks for the password) and
sends four new-airfoil predictions at once: all four should succeed, the slowest within about a
minute (at most `PREDICT_AT_ONCE`, 2, run together; the rest wait). Watch Cloud Run > aero-api >
Metrics > Memory utilization meanwhile; it should stay under about 80%. Everything the script
creates is deleted at the end. Also open the Vercel address in a normal and a private window,
start a guest in each, and check that neither sees the other's study.

**Cloudflare Turnstile** (free): dash.cloudflare.com > Turnstile > Add widget. Hostname: the
Vercel production domain (as in `CORS_ORIGINS`). Widget mode: Managed. It shows a site key
(public) and a secret key. The secret goes into Secret Manager, the site key into a setting; the
frontend reads the site key from the API, so Vercel needs no change.

```bash
read -rs V && printf '%s' "$V" | gcloud secrets create aero-turnstile-secret --data-file=-; unset V
gcloud secrets add-iam-policy-binding aero-turnstile-secret \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
read -r SITE_KEY
gcloud run services update aero-api --region "$REGION" \
  --update-secrets TURNSTILE_SECRET_KEY=aero-turnstile-secret:latest \
  --update-env-vars TURNSTILE_SITE_KEY="$SITE_KEY"
```

Reload the sign-in page: "Try as guest" now shows the check and stays disabled until it passes.
To close guest access again: `--update-env-vars GUEST_ENABLED=false`.

Costs lists each guest account as its own row ("Guest 12"), with a short network value: guests
with the same value on the same day came from the same address. Guest accounts are deleted
after 7 days; their costs then appear under "Deleted guests".

## Costs

Every chat turn, prediction and OpenFOAM run is stored with an estimated cost (decision 0025):
LLM tokens at `COST_LLM_INPUT_PER_M` / `COST_LLM_OUTPUT_PER_M`, API time at
`COST_COMPUTE_PER_S` (Cloud Run list price for 2 vCPU and 4 GiB), and `COST_OPENFOAM_RUN_USD`
per run until the job reports how long it ran; then the run is charged its duration at
`COST_OPENFOAM_PER_S` (set in `deploy/openfoam-job.env.yaml`). Admins see them under Costs (account menu). When the month's estimate reaches
`MONTHLY_BUDGET_USD` ($8), guests and accounts are paused until the 1st; admins can still use
the app. Change any of these with
`gcloud run services update aero-api --region "$REGION" --update-env-vars NAME=VALUE`.

## Checking

- Sign in on the Vercel address as admin; ask the agent for a prediction. The first new airfoil
  after the instance wakes takes about 25 s (start-up plus the panel method); later ones about
  15 s, a new angle on the same airfoil about 2 s.
- Logs: `gcloud run services logs read aero-api --region "$REGION" --limit 50`.
- `FORWARDED_HOPS=1` takes the last `X-Forwarded-For` entry as the visitor's address; step 10
  checks it before guests are let in.
