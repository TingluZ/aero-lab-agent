# aero-lab-agent

An engineering agent for airfoil aerodynamics. A language model reads the request, a neural
surrogate answers it in seconds, a trust gate decides whether that answer can be believed, and
an OpenFOAM solver checks the cases the gate doubts.

- **Ask in plain language**: "lift curve of NACA 2412 from 0 to 10 degrees at Re 3 million".
  The agent (Pydantic AI, OpenAI or Claude) turns it into cases, runs them and explains the result.
- **Surrogate**: the GraphSAGE model from
  [airfrans-fno-gnn](https://github.com/TingluZ/airfrans-fno-gnn) (forces-v3), run on any NACA
  4- or 5-digit airfoil as the mean of 3 seeds. On the 200 AirfRANS test airfoils, through this
  app: Cl MAE 0.0085, Cd within 4.4% of CFD at the median.
- **Trust gate**: every answer is marked trusted, doubtful or out of envelope, with the reasons.
  The verdict covers Cl, Cd and the flow field together.
- **Solver check**: doubtful cases go to an OpenFOAM worker (simpleFoam, k-omega SST, the
  AirfRANS setup on a generated 68k-cell C-grid; Cl within 0.004 and Cd within 3% of AirfRANS
  CFD on average). Its answer replaces the surrogate's and scores it.
- **Grounded numbers**: tables and plots are built from stored results, and every number in the
  agent's text is checked against them before the reply is accepted.

## Why

Early aerodynamic design needs hundreds of flow evaluations. A RANS solve is trusted but slow; a
trained surrogate is fast but can be silently wrong outside its training data. This project
measures how many solver runs a calibrated trust gate can avoid while keeping answers within a
fixed error of CFD.

## How it works

```text
request ──► agent (LLM) ──► tools ──► Predictor (GNN surrogate) ──► trust gate
                 ▲                                                    │
                 │                     trusted ◄──────────────────────┤
                 │                                                    │ doubtful
                 │                                                    ▼
   reply built from stored results ◄── results table ◄── OpenFOAM worker (jobs queue)
```

### How a prediction is made

1. `naca.py` builds the airfoil with the same formulas AirfRANS used for its dataset.
2. `morph.py` maps a real AirfRANS mesh onto it, keeping the boundary-layer spacing the model
   was trained on (decision 0014). It does this for the 2 most similar of 20 template meshes.
3. `panel.py` solves potential flow around the morphed airfoil (Hess-Smith panel method, once
   per mesh; any angle is a sum of two cached unit flows), the model's extra input.
4. `gnn.py` runs the 3 GraphSAGE seeds in NumPy (decisions 0013, 0022); `forces.py` integrates
   their pressure and predicted wall shear into Cl and Cd; `fields.py` saves the fields for the
   viewer (`GET /api/cases/{id}/field`). A new airfoil takes ~19 s on 4 cores, another angle on
   it ~1.5 s.
5. `trust.py` gives the verdict: envelope and airfoil family (hard limits), then novelty against
   the training set, the seeds' and the meshes' disagreement, physics checks and thin-airfoil
   theory below 10 deg (decisions 0015, 0017, 0022). The verdict covers lift, drag and the field
   alike (decision 0029).

### How a case is checked with CFD

The worker (`app/worker.py`) claims queued jobs from the `jobs` table (decision 0005). For each
one, `app/cfd/` writes a structured C-grid and an OpenFOAM case, runs simpleFoam with live
residuals and force coefficients (decision 0020), and stores the result only if the run settles.
An unsettled run is kept and can be continued from the CFD run tab (decision 0021).

## Validation

| Report | What it checks |
| --- | --- |
| [forces-v3 on the test set](docs/validation/2026-12-30-forces-v3-test-set.md) | The app's GNN path on all 200 AirfRANS test airfoils, and the NumPy port against PyTorch |
| [OpenFOAM vs AirfRANS](docs/validation/2026-12-23-openfoam-vs-airfrans.md) | The solver check on 20 test cases, and the trust gate's curve |
| [Edge cases](docs/validation/2026-12-30-edge-cases.md) | The GNN and gate at the edges of the input envelope, checked with OpenFOAM |
| [Seed-ensemble gate vs CFD](docs/validation/2026-12-23-seed-gate-vs-cfd.md) | The app's GNN answers and trust verdicts on 20 test cases (forces-v2) |

The gate's thresholds were set on the same test cases they are reported on.

## Run it

```bash
# One settings file for Docker and non-Docker runs: backend/.env
cp backend/.env.example backend/.env
# In backend/.env: set JWT_SECRET_KEY (openssl rand -hex 32) and OPENAI_API_KEY,
# and PREDICTOR=gnn to use the GNN (the example file starts with the analytic thin-airfoil baseline)

# The GNN's model files (public Hugging Face repo, ~90 MB, forces-v3 branch) -> backend/artifacts/airfrans-gnn
cd backend && uv run python scripts/fetch_gnn_artifacts.py && cd ..

# Everything in Docker (PostgreSQL, API, worker), from the repo root
docker compose up --build            # API docs at http://localhost:8000/docs
# The worker image is OpenCFD's OpenFOAM v2606 (amd64 or arm64), OPENFOAM_PROCS=4 by default.

# Front end (hot reload)
cd frontend && npm ci && npm run dev  # http://localhost:5173
```

Sign-up is closed by default (decision 0023). Create the first account from the command line,
or set `SIGNUP_OPEN=true` in `backend/.env` for a private setup:

```bash
cd backend && uv run python scripts/create_user.py <username> --admin   # asks for the password
```

Without Docker, the backend falls back to SQLite:

```bash
cd backend                            # uses backend/.env from above
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run python -m app.worker           # in a second terminal (SOLVER=openfoam needs OpenFOAM installed)
```

### Tests and checks

```bash
cd backend && uv run pytest -q        # SQLite, no server needed
cd backend && uv run ruff check . && uv run ruff format --check .
cd frontend && npm run build
```

CI runs the same three on every pull request (`.github/workflows/ci.yml`).

### Deploy

The hosted demo runs on Cloud Run, Supabase and Vercel; first-time setup is in
[docs/deploy.md](docs/deploy.md). To ship a merged change to the API (Vercel rebuilds the
frontend on every push to `main` by itself):

```bash
cd backend
gcloud run deploy aero-api --source . --region europe-west1
```

This keeps the service's settings, secrets and storage mount. Don't re-run the first-time deploy
command from the guide on the live service: its `--env-vars-file` replaces every setting and
drops the Vercel address from `CORS_ORIGINS`.

OpenFOAM runs in a Cloud Run job. After a change to the solver worker (`app/worker.py`,
`app/cfd/`), rebuild its image and point the job at it, from `backend/`:

```bash
IMAGE="europe-west1-docker.pkg.dev/$(gcloud config get-value project)/cloud-run-source-deploy/aero-worker"
gcloud builds submit --config ../deploy/cloudbuild.worker.yaml --substitutions _IMAGE="$IMAGE"
gcloud run jobs update aero-openfoam --image "$IMAGE" --region europe-west1
```

## Ask the agent

Open **Studio**, pick or create a study, and ask in the agent panel, for example:

- "Lift curve of NACA 2412 from 0 to 10 degrees in steps of 2 at Re 3 million"
- "Compare NACA 2412 and 4412 at 4 degrees, 50 m/s. Which gives more lift and by how much?"
- "NACA 2412 at 20 degrees" (it asks for the speed, then warns that 20 degrees is outside the
  training range and asks before predicting)

The model is the `AGENT_MODEL` setting, e.g. `openai:gpt-6-luna` or
`anthropic:claude-sonnet-5-5` (decision 0006).

## Public demo access

For a public deployment (decision 0023), visitors can **try as guest**: an anonymous account
that can use the surrogate and the chat within daily limits, sees only its own studies and is
deleted after 7 days. The same browser resumes that guest after logging out, with its studies
and daily count (decision 0030). Accounts created by an admin can also queue OpenFOAM runs, within their
own limits. An optional Cloudflare Turnstile check guards guest sign-in. Every chat turn,
prediction and solver run is stored with an estimated cost; admins see the month's spend under
**Costs**, and the demo pauses for everyone but admins once it reaches the monthly budget
(decision 0025).

## Evals

38 prompts that check parsing, asking back, comparisons, grounding and trust verdicts
(`backend/evals/cases.yaml`, decision 0008). CI runs them with a scripted model; run them
against real models with API keys:

```bash
cd backend
uv run python -m evals.run -m openai:gpt-6-luna -m anthropic:claude-sonnet-5-5
```

## Project structure

```text
aero-lab-agent/
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app: routers, CORS, uploaded images
│   │   ├── config.py          Settings, read from backend/.env
│   │   ├── llm.py             AGENT_MODEL → model; the only place that knows LLM providers
│   │   ├── worker.py          Solver worker: claims jobs, runs OpenFOAM, scores the surrogate
│   │   ├── observability.py   Logfire tracing (off without a token)
│   │   ├── api/               Routes: auth, users, files, studies and cases
│   │   ├── agent/             Agent and tools, grounding check, code-built report, scripted test model
│   │   ├── surrogate/         The surrogate, reached only through predictor.py
│   │   │   ├── predictor.py   Predictor interface: GNN or thin-airfoil baseline
│   │   │   ├── naca.py        NACA 4- and 5-digit geometry
│   │   │   ├── morph.py       Morph an AirfRANS mesh onto a new airfoil
│   │   │   ├── panel.py       Hess-Smith panel method (potential-flow input)
│   │   │   ├── gnn.py         GraphSAGE inference in NumPy, no PyTorch
│   │   │   ├── forces.py      Cl and Cd from surface pressure and wall shear
│   │   │   ├── fields.py      Fields saved for the viewer
│   │   │   ├── envelope.py    The AirfRANS training range
│   │   │   └── trust.py       Trust gate: trusted, doubtful or out of envelope
│   │   ├── cfd/               OpenFOAM: C-grid mesh, case files, runner, live monitor, readers
│   │   ├── services/          Studies, cases, chat turns, job queue, guests, usage limits
│   │   ├── models/            Tables: users, studies, cases, results, jobs, messages, usage events
│   │   ├── schemas/           Request and response models
│   │   ├── dependencies/      Auth dependencies for routes
│   │   ├── utils/             JWT, password hashing, sign-in rate limit
│   │   └── common/            Response envelope and exceptions
│   ├── evals/                 Agent eval prompts (cases.yaml), harness and runner
│   ├── migrations/            Alembic migrations
│   ├── scripts/               Fetch model files, create users, validation runs, gate curve
│   ├── tests/                 pytest suite and small reference models
│   ├── Dockerfile             API image (downloads the GNN at build time)
│   └── Dockerfile.worker      Worker image on OpenFOAM v2606
├── frontend/                  Vue 3 + Element Plus + ECharts
│   └── src/
│       ├── views/             Studio, sign-in, register, profile, password, users and costs (admin)
│       ├── components/studio/ Case tree, parameters, agent panel, lift curve, Cp, field viewer, trust badge
│       ├── lib/               NACA geometry, field decoding, colour maps, CFD run helpers
│       └── api/               API clients
├── docs/
│   ├── decisions/             Why each technical choice was made (0001 to 0030)
│   ├── validation/            Accuracy reports against CFD, with raw rows
│   ├── deploy.md              Hosting on Cloud Run, Supabase and Vercel
│   └── dev-log.md             What changed each session
├── deploy/                    Cloud Run service and OpenFOAM job settings (no secrets)
├── docker-compose.yml         PostgreSQL + API + worker
└── .github/workflows/         CI (lint, tests, eval smoke run, frontend build), database keep-alive
```

## Credits

The login, user and upload scaffold started from a tutorial project
([lab-agent](https://github.com/TingluZ/lab-agent)); see `docs/decisions/0001`.
Training-range constants follow AirfRANS (Bonnet et al., 2022).

## License

The code is under the [MIT License](LICENSE). The AirfRANS dataset is published under the Open
Database License (ODbL). The surrogate was trained on it; its weights are fetched from Hugging
Face (`backend/scripts/fetch_gnn_artifacts.py`) and are not stored in this repository.
