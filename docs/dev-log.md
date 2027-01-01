# Dev log

Newest first. One entry per working session: what changed, how it was checked, what's next.

## 2027-01-01 · Visitor count and last-active times

**Changed**
- Vercel Web Analytics on the frontend (`@vercel/analytics`, mounted in `App.vue`): page views,
  visitors and referrers, no cookies, including people who open the link and leave (decision 0031).
  It reports once Analytics is enabled in the Vercel project.
- Costs page, "By user": First seen and Last active (first and last start, message, prediction or
  run in the month). Users page: Last active (latest such action). Both from `usage_events`; no
  migration. Times show in the viewer's time zone.

**Checked**: pytest (costs and auth tests, a new one for the Users list), ruff, `npm ci` from the
lockfile, `npm run build`, Prettier. Playwright against a local API (SQLite, thin predictor):
both pages show the new columns; an account with no usage shows "–".

## 2027-01-01 · Guest sessions survive logging out

**Changed**
- Logging out as a guest deleted the guest's token, and "Try as guest" always makes a new account,
  so the guest's studies became unreachable and the daily message count started again at 10/10.
  The browser now keeps the guest's token as `guestToken`, and the sign-in page offers
  "Continue guest session", which resumes the same guest: same studies, same count, no bot check
  (decision 0030). An expired or deleted guest is forgotten and "Try as guest" works as before.
- Logging out as a guest asks "Keep my studies" or "Delete my studies" (for shared computers).
  Signing in with an account in between leaves the saved guest alone.
- Frontend only; the API needs no redeploy.

**Checked**: `npm run build`, type check, Prettier. Playwright against a local API (SQLite, thin
predictor): guest creates a study, logs out keeping it, "Continue guest session" returns the same
account and study; an account sign-in and logout in between still resumes the same guest;
"Delete my studies" leaves the same guest with no studies; a bad saved token falls back to
"Try as guest" and is removed.

## 2027-01-01 · New study button during a reconnect

**Changed**
- The + beside Studies (and New study in the agent panel) dropped the click without a word while
  the Studio was reconnecting, which happens after coming back to the tab when the server has
  scaled to zero. The click now waits for the reconnect and then creates the study; if the
  server stays unreachable it says so. Run surrogate and chat with no study open wait the same way.
- Both buttons show a spinner and ignore repeat clicks until the new study opens.
- The header shows "Reconnecting…" or "Can't connect · Try again" beside the study name, not only
  when no study is on screen. `openStudio()` shares one load between callers.

**Checked**: `npm run build`, type check, Prettier. Playwright against a local API with
`GET /api/studies` blocked during a reconnect: on main a click on + made no study; now the
spinner shows and the study appears once the server answers. With the server kept unreachable
the header says "Can't connect" and a message appears. A guest at the study limit (set to 3)
gets the limit message.

## 2027-01-01 · Fixes from the audit before sharing the demo

**Why**: a read-only audit before sharing the demo publicly found one way to break it for
everyone and a few rough edges for first-time visitors.

**Changed**
- Study descriptions are capped at 500 characters (they had no limit, so a guest could store
  megabytes per request and fill the free 500 MB database). A guest can keep at most
  `GUEST_STUDIES_MAX` (20) studies at once; accounts are not capped.
- Run surrogate waits up to 300 s, like chat (it used axios's 30 s default, while a new airfoil on
  a fresh server can take two minutes). If the request still drops, the Studio reloads the study
  so the case appears once the server has saved it. A timeout now says the server took too long
  instead of "Internet error".
- Link previews: description, Open Graph and Twitter tags in `frontend/index.html`, with a
  1200x630 Studio image (`frontend/public/og-image.png`).
- MIT `LICENSE`, and a README note on the AirfRANS dataset's ODbL licence.
- Docs: decision range 0001 to 0029, 38 eval prompts, the deploy guide's intro (guests and
  OpenFOAM start off and are turned on in steps 9 and 10), the agent's welcome says 4- or 5-digit
  airfoils. Leftover scaffold comments translated.

**Checked**: `pytest` 225 passed, 1 skipped (new `test_guest_cannot_fill_the_database_with_studies`),
ruff check and format, Prettier, `npm run build` (og-image.png copied to `dist/`).

**Next**: the audit's other "fix soon" items (token cap per chat turn, prediction usage recorded
before predicting, retry on the sign-in page's config call, CORS on 500 errors, per-network guest
limits); check the preview with LinkedIn's Post Inspector after the Vercel deploy.

## 2027-01-01 · The Studio reloads reliably after a phone switches apps

**Why**: on an iPhone, coming back from other apps showed the empty first-visit welcome, with no
study and no message counter. A reload a few minutes later brought the study back. Safari had
reloaded the page in the background, and the reload reached an API instance that had scaled to
zero. The study-list request failed, nothing retried it, and the Studio showed the welcome as if
the account had no studies.

**Changed** (frontend only)
- Opening the Studio retries the study list and the open study (waits of 2, 4, 8 and 15 s).
  Meanwhile the top bar says "Loading…" or "Reconnecting…" and the agent panel says the same
  instead of showing the welcome. Chat, Run surrogate and New study wait until loading is done.
  After the last try the Studio says "Can't connect" and offers Try again.
- Back on the page after 20 s or more away (`visibilitychange`, or `pageshow` from the
  back-forward cache), the Studio re-reads the studies and the open study.
- With no study in the URL or the last view, it opens the newest study, not the oldest
  (`GET /api/studies` lists the newest first).
- A study ending on a question with no reply, stored less than 330 s ago (the API's 300 s
  timeout and a little), shows "Working" with the time since it was asked and re-reads the
  messages every 4 s until the reply arrives. Past that it says no reply arrived. This covers a
  page that reloaded or lost the chat request while the server was still answering.
- FieldViewer handles WebGL context loss: three.js redraws once the context comes back. If the
  page is showing and it hasn't come back after 3 s, the Studio remounts the viewer on a new canvas.

**Checked**: `npm run type-check`, `npm run build`, Prettier. Playwright at iPhone 13 size against
a mocked API: a study list that fails twice then loads, one that never loads (5 tries, then
Try again), an unanswered recent question whose reply arrives, an old unanswered one, a 5 s versus
30 s absence, and WebGL context loss with and without a restore (`WEBGL_lose_context`).

**Not verified**: whether Cloud Run finishes a chat turn after the browser drops the request. If
it doesn't, the Studio shows "No reply arrived" after the wait instead of the answer.
## 2027-01-01 · One trust verdict, no separate drag flag

**Changed** (decision 0029)
- The trust gate returns one verdict for the whole prediction. The drag flag
  (`trust["drag"]`, `drag_validated`, `drag_note`) is gone from the gate, the predictor, the agent's
  tool results, the worker and the Studio. It dated from forces-v2, whose lift could be trusted
  while its drag could not. With forces-v3 it only repeated the verdict.
- Agent prompt: a case that isn't trusted gets one caveat with its reasons, without singling out
  drag. With `solver_check_not_queued` (guests) it says no check runs and why. The thin-airfoil
  remark adds that its Cd is rough.
- Studio: Cd and L/D are no longer muted for doubtful cases. The verdict badge and panel carry
  the doubt, and the doubtful sentence says Cl, Cd and the flow field may all be off.
- Evals: `flags_drag` became `quotes_drag`, which fails a drag-only caveat. New case
  `compare-doubtful-drag` (2412 vs 4412, 4 deg, Re 3 million, where the 4412 is doubtful on mesh
  sensitivity).

**Checked**: `pytest` (224 passed), ruff, `npm run build`, Prettier. Cause reproduced on forces-v3:
NACA 4412 at 4 deg, Re 3 million gives Cl 0.865, Cd 0.0120, doubtful on the mesh check only
(0.0122 against 0.01, the same at 3 and 5 deg). Real-model evals not run here (no API key).

## 2027-01-01 · Flow tab on phones: header and coefficients above the field

**Changed**: on the phone Flow tab the toolbar, case header and coefficients form a column above
the field instead of floating over it side by side, where the "vs base" box covered the longer
header (Re, the trust reason). Coefficients are one row of three cells with the change against
the base under each; a long trust reason wraps. Desktop unchanged.

**Checked**: `npm run build`, Prettier; Playwright at iPhone 13 size with a doubtful case
("Mesh sensitivity") and at 1440 px desktop.

## 2027-01-01 · First visit: chat straight away, warm-up, visible wait

**Changed** (decision 0028)
- The chat box and Run surrogate work with no study open: the Studio creates "New study" on the
  first message or run, and the agent names it as before. The agent panel's "New chat" button is
  now "New study", matching the + in the studies rail.
- The empty Agent panel shows a fixed welcome (what the agent does, the trust labels, a guest's
  messages left) and three starter prompts that send on click. The empty viewport note has an
  "Ask the agent" button when the agent panel is hidden or on phones.
- `POST /api/warm` (`Predictor.warm`, `WARM_AIRFOILS`): the Studio sends it on open so a fresh
  instance loads the GNN and prepares the starter airfoils before the first question. No result
  or field is stored; no allowance is used; compute is recorded as a `warm` cost row.
- Chat waits up to 300 s (was 120 s, shorter than a cold first answer). "Working" shows seconds
  elapsed and, after 8 s, why a new airfoil takes longer.

**Checked**: `pytest` (warm-up on the GNN fixture: prepares once, caches, writes no field, one
cost row; guests can call it without spending messages), ruff, `npm run build`, type check;
Playwright screenshots of a new guest on desktop and at 390 px (welcome, empty Flow with the
button, a starter prompt creating the study, the timer with a delayed reply).

## 2027-01-01 · Why a result is doubtful, in the Studio

**Changed**
- Trust badges in the case header and on the case cards open a panel that explains the
  verdict: a sentence on what it means for the numbers, the failed checks first with the gate's
  stored value against its limit and a bar, the passed checks folded away, the drag note, and
  two next steps (Verify with OpenFOAM, or Ask the agent, which fills the chat box). A popover
  on a wide screen, a sheet from the bottom on a phone. The hover tooltip it replaces never
  showed on touch screens and used internal check names.
- The case header names the failed check beside the badge ("Doubtful · Mesh sensitivity").
- `lib/trust.ts` has one table of plain names and explanations per gate check. Values come
  only from `case.trust.reasons`, as the gate stored them; nothing new is computed.
- The case header's badge row takes clicks (the overlay around it still passes them to the
  field view).

**Checked**: `npm run build` (type check included), Prettier; Playwright at 1440 px and
iPhone 14 with the thin-airfoil predictor and one case's stored trust block edited to a
forces-v3-style doubtful verdict (mesh check failed): panel, sheet, and the prefilled question.
## 2027-01-01 · Rounded numbers in the agent's answers

**Changed** (decision 0007, update): tool results reach the model with floats rounded to 4
significant figures, so answers read "Cl 1.343" instead of "Cl 1.34317566391271". Stored
results and the answer table are unchanged; the grounding check allows both the full and the
rounded values.

**Checked**: 222 tests pass (2 new: the scripted model sees rounded values and its answer passes
the check; `round_for_model` leaves ints and booleans alone), ruff.

## 2026-12-31 · The Studio on phones

**Changed** (decision 0027)
- Under 900 px wide the Studio shows one panel at a time with a bottom tab bar: Agent, Flow,
  Charts, Cases. Picking a case opens Flow; OpenFOAM actions open Charts; tabs with something
  new get a dot. The desktop layout and its stored panel sizes are unchanged.
- Flow on a phone: toolbar in one row that scrolls sideways, case name and coefficients under
  it, colour legend at the bottom. The camera moves back on tall, narrow screens so the inflow
  arrows and wake fit; one finger pans in 2D; a tap reads the flow.
- `100dvh` page height, safe-area padding under the tab bar, 16 px chat input on touch screens.

**Checked**: `npm run build` (type check included), Prettier; Playwright screenshots with the
GNN at iPhone 13 (390 px: no sideways scroll, all four tabs, a card tap opening Flow), iPad
portrait and 1440 px desktop (same layout as before).

## 2026-12-31 · Ready for guests: per-guest costs, prediction limit, live check script

**Changed**
- Costs: one row per guest account ("Guest 12") with a short network value from the address
  hash; purged guests' usage shows as "Deleted guests" (decision 0025, update).
- `PREDICT_AT_ONCE` (2): GNN predictions beyond it wait, so several new airfoils at once can't
  exhaust the 4 GB instance (about 1.2 GB each).
- `scripts/smoke_demo.py`: run against a deployed API; checks guest isolation and restrictions
  and times parallel predictions as admin, then deletes what it made.
- `docs/deploy.md` step 10: address check, guests on, the script, Cloudflare Turnstile keys.
  `LIMIT_CONTACT` is "message me on LinkedIn".

**Checked**: 220 tests pass (1 new for the prediction limit; the costs test now covers guest
rows), ruff, `npm run build`; the script against a local server with guests on and sign-up
closed: all checks passed.

## 2026-12-31 · OpenFOAM runs as a Cloud Run job

**Built** (decision 0026)
- `app/services/solver_launcher.py`: queueing a run starts one execution of the worker job
  (`OPENFOAM_JOB`) through the Cloud Run Admin API; if it can't start, the run fails at once.
- Worker drain mode (`WORKER_DRAIN`): runs the queue, then exits. Stale running jobs are only
  those whose row has been quiet for `WORKER_STALE_MINUTES`, since executions can overlap.
- Unsettled runs are archived to `OPENFOAM_ARCHIVE_DIR` (the bucket) and unpacked on Continue;
  pruning handles archives too.
- Each run's cost estimate is replaced by its duration at `COST_OPENFOAM_PER_S`.
- `deploy/openfoam-job.env.yaml`, `deploy/cloudbuild.worker.yaml`, `docs/deploy.md` step 9.

**Checked**: 219 tests pass (9 new in `tests/test_cloud_worker.py`), ruff. Not checked: the
worker image build, Open MPI on Cloud Run and the IAM steps (no Docker registry access here).

## 2026-12-31 · Deploy guide: updating a live service; Costs page error state

**Changed**: `docs/deploy.md` has an Updating section: later versions ship with
`gcloud run deploy aero-api --source . --region "$REGION"`, which keeps settings, secrets and
the bucket mount. Re-running the first deploy command would replace every environment variable
(`--env-vars-file`) and drop `CORS_ORIGINS`. The Costs page says why it is empty when its
request fails (a 404 there means the API predates the page).

**Checked**: `npm run build`.

## 2026-12-31 · Cost tracking, monthly budget switch, admin Costs page

**Built** (decision 0025)
- Every `usage_events` row gets `cost_usd`: chat turns from tokens plus duration, panel
  predictions from their duration (agent predictions are covered by their turn), OpenFOAM runs
  at a fixed estimate. Rates are settings (`COST_*`).
- `MONTHLY_BUDGET_USD` (8): past it, chat, predictions and OpenFOAM are refused for guests and
  accounts until the 1st; admins are exempt.
- `GET /api/admin/costs?month=YYYY-MM` and the admin Costs page (tiles, by kind, by account with
  guests pooled, by day).
- Users page: passwords 8 to 128 characters, matching the API (it asked for 3 to 10).
- `docs/deploy.md`: Google's Cloud Run spend cap and its caveats, a clearer billing-account step,
  a Costs section. README tree lists the deploy files.

**Checked**: 210 tests pass (4 new in `tests/test_costs.py`), ruff, `npm run build`; the Costs
page in a browser with seeded rows.

**Next**: OpenFOAM as a Cloud Run job (planned, not built); open the guest demo.

## 2026-12-31 · Cloud deployment: Cloud Run, Supabase, Vercel

**Built** (decision 0024, guide `docs/deploy.md`)
- `backend/Dockerfile` downloads the GNN from Hugging Face at build time (`FETCH_GNN=0` in
  Compose, which mounts it) and serves on `$PORT`; `backend/.gcloudignore` for source deploys.
- `deploy/cloudrun.env.yaml`: the service's plain settings (guests and OpenFOAM off, fields and
  uploads under the bucket mounted at `/data`, `FORWARDED_HOPS=1`).
- `DATABASE_URL` accepts the plain `postgresql://` string hosts show; PostgreSQL engines use
  `pool_pre_ping` and a small pool; Alembic escapes `%` in the URL.
- `OPENFOAM_ENABLED` setting: off means nobody can queue a run, and the UI says why.
- `/health` runs one query; `.github/workflows/keepalive.yml` pings it every three days.
- `frontend/vercel.json` (page paths go to the app); avatars load from the API's host.
- `scripts/create_user.py` runs with only `DATABASE_URL` set.

**Checked**: 206 tests pass, ruff, `npm run build`; the container command run locally with
`PORT=8080` (migrations, `/health` with the database ok), and the account script against it.
Not run: the Docker build (the image registries are blocked from the cloud container), the
deploy itself.

**Next**: deploy following the guide; then cost tracking, guests on, the OpenFOAM job.

## 2026-12-31 · README: clearer overview and a project structure section

**Changed**: `README.md` only. The status paragraph became a short feature list; new sections
for the request flow, the CFD check, the validation reports, tests and checks, public demo
access, and an annotated project tree in place of the layout table. The run steps now say to
set `PREDICTOR=gnn` (the example `.env` starts with the thin-airfoil baseline) and to create the
first account with `scripts/create_user.py`, since sign-up is closed by default.

**Checked**: every path in the tree and every linked report exists; commands match `CLAUDE.md`
and `.github/workflows/ci.yml`.

## 2026-12-30 · Public demo, step 1: guests, closed sign-up, daily limits

**Built** (decision 0023)
- Guest sessions: `POST /api/auth/guest` creates an anonymous `guest` account (surrogate and chat
  only), optional Cloudflare Turnstile check, guests deleted with their studies after 7 days.
  `GET /api/auth/config` tells the sign-in page what is on.
- `usage_events` table (migration `b4bcf33b9424`) and `app/services/usage_service.py`: daily
  limits per guest, per hashed network address and for all guests together; per-account chat
  and OpenFOAM limits (3 a day, one at a time, 60 a month in total). The agent queues no
  automatic solver check for a guest or an account at its limit, and a prediction limit stops
  a sweep part-way with a note to the model. `GET /api/user/usage` for the UI.
- Sign-up closed unless `SIGNUP_OPEN=true`; `scripts/create_user.py` makes the first admin.
- Uploads need a non-guest account and get random names; only images are served at `/uploads`.
  Five failed sign-ins per address and account name lock that pair for 15 minutes.
- Frontend: "Try as guest" with the Turnstile widget and a privacy note on the sign-in page, a
  "messages left today" counter in the top bar, OpenFOAM controls hidden for guests.

**Checked**: 200 tests pass (16 new in `tests/test_public_demo.py`), ruff, `npm run build`;
the guest flow clicked through in the browser with the analytic predictor. Not run: real-model
evals, Turnstile against Cloudflare (needs a site key), PostgreSQL.

**Next**: step 2, cost estimates on usage rows, an admin cost page and a monthly budget switch;
then the Cloud Run deployment, where `FORWARDED_HOPS` has to be checked against the real
X-Forwarded-For header.

## 2026-12-30 · App icon: airfoil instead of the lab-agent flask

**Built**: `frontend/public/favicon.svg` (a cambered airfoil at a few degrees incidence with one
streamline over it, teal on the workstation background), a matching `favicon.ico` (16, 32, 48 px)
and `apple-touch-icon.png`, linked from `index.html`. The old flask favicon and the unused
`src/assets/imgs/logo.png` came from lab-agent and are gone. The in-app brand mark was already
an airfoil, so nothing else changed.

**Checked**: `npm run build`; the icon rendered at 16, 32 and 48 px.

## 2026-12-30 · Agent: no "drag is validated" remark on trusted cases

**Built**: rows sent to the LLM carry `drag_validated` only when it is false (`report.without_note`),
and the prompt says a trusted case needs no further remark. T saw "This case is trusted, and drag
is validated." from gpt-6-luna: the flag on every trusted row invited it. Doubtful cases keep the
drag caveat; the UI still gets the full row.

**Checked**: 184 tests pass (a test on the rows the LLM sees; the eval `drag` check accepts
"This case is trusted."). Not run: real-model evals.

## 2026-12-30 · OpenFOAM check of the trust gate at the envelope edges

**Built**
- `scripts/validate_edge_cases.py`: 12 fixed corner cases (thinnest and thickest sections, 14 to
  15 degrees, -5 degrees, slowest and fastest inflow) through the app's GNN path and gate, then
  the worker's OpenFOAM runner; resumable JSON rows and a markdown summary.

**Checked**: all 12 on the medium mesh, the 2 thin trusted sections again on the fine mesh
(docs/validation/2026-12-30-edge-cases.md). Trusted cases with a credible reference: Cl error at
most 0.038, Cd within 6%. The medium mesh overstated a thin section's Cd by 47% (fine mesh
agrees with the GNN to 6%). The doubtful verdicts were deserved (one GNN answer 0.5 off in Cl,
caught). Two trusted cases at 14 to 15 degrees diverged in OpenFOAM, also with gentler
relaxation, so they have no reference. No threshold change.

**Next**: thin sections on the fine mesh in the worker; a gentler solver start near stall.

## 2026-12-30 · Evals: a needless drag warning fails too

**Built**: the `drag` eval check now goes both ways. When every stored case's drag is validated
(trusted forces-v3), an answer that calls drag unvalidated or unverified fails
(`UNVALIDATED_WORDS`); softer wording such as "reads slightly high" is allowed, since the
validated note says that itself. The agent prompt says to quote Cd without the caveat when
drag_validated is true. T's gpt-6-luna run before this change: 37/37.

**Checked**: unit tests for both directions on `score`; 69 eval and agent tests pass. Not run:
real-model evals with the stricter check.

## 2026-12-30 · forces-v3: lift and drag from the GNN, drag validated where trusted

**Built**
- `app/surrogate/panel.py`: the training repo's Hess-Smith panel method, plus superposition (one
  solve for a unit x flow and one for a unit y flow give every angle), cached per mesh.
- `gnn.py`: the forces-v3 options (panel-pressure input, freestream units, wall-shear output) read
  from each checkpoint; `predict_all` returns fields and wall shear. `forces.integrate` takes the
  shear for friction and AirfRANS's point-normal rule for pressure.
- `GnnPredictor`: panel field per mesh, seeds' shear averaged, signals `cd_seeds`, `cp_inv_min`,
  `drag_validatable`; mesh check on 2 meshes instead of 3.
- `trust.py`: thresholds at each signal's 97.5th percentile on the test set; drag validated for a
  drag-trained model in a trusted case. Evals: the drag caveat is owed only for unvalidated drag.
- `scripts/validate_gnn_test_set.py` + `airfrans_test_forces.json`: the app's path on all 200
  test airfoils, against AirfRANS's CFD forces; `fetch_gnn_artifacts.py` defaults to `forces-v3`.
  Decision 0022.

**Checked**: NumPy against PyTorch on the real weights (1e-6) and on a tiny model with every
option (CI). App integration equals the training repo's per-case Cl and Cd on the exported
meshes. All 200 test airfoils through the app: Cl MAE 0.0085, Cd median error 4.4%, no negative
Cd; 29 doubtful, trusted ones Cl MAE 0.0068 and Cd 3.7% median
(docs/validation/2026-12-30-forces-v3-test-set.md). 177 tests pass. Not run: Docker, real-LLM
evals, OpenFOAM against the new answers.

**Next**: re-run T's gpt-6-luna evals (drag caveat now conditional). OpenFOAM runs at the edges
of the parameter box to check the thresholds where they matter. A new airfoil takes ~19 s; if
that hurts, the panel fields could be cached on disk per airfoil.

## 2026-12-24 · Continue an unsettled OpenFOAM run, and a cap per run

**Built**
- `OpenFoamRunner.run` moves a run that hits its cap unsettled to `cfd-runs/kept/`; `resume`
  carries on from its last iteration. `POST /cases/{id}/verify` takes `max_iterations` (a new run,
  1000 to 20,000; default 3000) or `continue_by`. The worker prunes kept states (5 at most).
  Migration `b2ebd2367b17`, a `cfd-runs` Docker volume, decision 0021.
- Studio: CFD run has Continue (+500, +1000, +2000) and a limit for a new run; a card that can go
  on has Continue (+1000). Retry on one that can't opens CFD run, where the limit is raised.
- An unsettled run's fields are no longer written to the fields directory: nothing used them.

**Checked**: 167 tests pass, plus the real coarse OpenFOAM test (chroot of the worker image's
layers, 2606). Real medium-mesh NACA 2412 at 19.5 deg, 60 m/s through API, worker and page: stopped
at 3000 (mean Cl moving 0.027), continued to 4000 (0.007), then, after a worker restart, continued
again and settled at 4500: Cl 1.576, Cd 0.0747 against the GNN's 2.109 and 0.120. Not run: Docker.

**Next**: a settled Cl past stall is still steady RANS, so treat it as rough. A skin-friction (Cf)
curve for CFD-verified cases would show where the flow separates.

## 2026-12-24 · Studio: chart follows the variable, movable panels, base line fix

**Built**
- Base line bug: the base's field was fetched only when the base was set or a study opened, and
  skipped if the base was on screen at that moment, so the next case had no dashed line. The
  Studio now loads it whenever the base (or its best source) changes and keeps it.
- `ProfileChart.vue`: with |U|, Ux, Uy or nut selected, the first chart tab shows that quantity
  along a vertical line at a chosen x/c (slider, or drag the line on the 2D view), base dashed.
  These are zero on the wall, so a surface curve would be flat. The grid step is 0.005 chord:
  good for wake and outer flow, a few points at most in the boundary layer, and the chart says so.
- `lib/layout.ts`, `PanelDivider.vue`: Studies and Agent hide to a strip; dividers resize every
  panel (double-click resets); sizes are kept in localStorage and clamped to the window.
- Overlaps: Cp legend on its own row, wrapped status and error text on CFD run, `1k` iteration
  labels, whole-decade residual labels, training-range warning on its own line, wider cards.
- The 2D view draws the airfoil flat. As an extruded wing in perspective it drew about 16% too
  large and covered the field next to the wall.

**Checked**: type-check and build; in Chromium at 1440x800 and 1100x640 with real GNN fields:
the base-line case above, dragging the profile line and every divider, layout after a reload.

**Next**: a user-set iteration cap and continuing an unsettled OpenFOAM run.

## 2026-12-23 · Live CFD progress, tracing, Cp legend

**Built**
- `app/cfd/monitor.py` follows a simpleFoam run (residuals from its log, Cl/Cd from
  forceCoeffs); the runner streams each command's log and reports every 3 s. The worker keeps
  the snapshot on `jobs.progress` (migration `2ae73a0a45d5`), including after a failure, and
  re-queues jobs a stopped worker left running. `GET /cases/{id}/convergence`. Decision 0020.
- Studio: a "CFD run" tab with residuals (log scale) and Cl/Cd, the two windows the stopping rule
  compares shaded, the stage, iteration against the cap, and the drift against its tolerance.
  The page polls while a run is open, toasts when one finishes or fails, and loads OpenFOAM's
  fields once a check converges. Cards show queued / iteration / failed (with Retry).
- The URL carries `?study=&case=`, so a refresh stays on the case being viewed (it used to jump
  to the study's newest case).
- Surface Cp legend: colour = surface, line style = case, with the case names.
- Logfire: a span per surrogate call (verdict, failed checks, timing) and per OpenFOAM check
  (outcome, Cl/Cd, iterations, `gate_right`), with a child span per OpenFOAM step.

**Checked**: 151 tests pass (new: monitor parsing across split reads and segments, runner
progress against a fake OpenFOAM, worker/API progress, stale-job requeue), ruff clean, frontend
type-checks and builds. Ran API + worker + Vite here with a fake simpleFoam: the chart filled
in live, the refresh stayed on the case, the failure toast and card state showed. Not run here:
real OpenFOAM (no install in this container) and Docker; Logfire sending (tests never send).

**Next**: T rebuilds (`docker compose up --build`) and runs a case that should settle (e.g.
NACA 3512 at 7°). The two failed 19.5° runs are past the training range and near stall.

## 2026-12-23 · NACA 5-digit reflex airfoils

**Fixed**: NACA 23012 and 23112 gave the same shape and results. The reflex branch of
`_camber5` (copied from AirfRANS's generator) reduces exactly to the normal camber line; the
same bug is in the AirfRANS dataset, so the GNN never saw a real reflex airfoil. Reflex r and k1
now come from thin-airfoil theory (zero quarter-chord moment, design Cl); AirfRANS's Q = 1
simulations are read as the normal shape they are; the trust gate marks Q = 1 out of envelope so
it goes to OpenFOAM. `parse_naca` refuses 5-digit codes with no camber-line solution. The
frontend draws 5-digit outlines (case cards and the viewer before a field exists). Decision 0019.

**Checked**: 150 tests pass (new: reflex Cm_c/4 = 0 and Cl_design 0.3 for 221-251, AirfRANS Q = 1
names give the normal shape, gate fails Q = 1), ruff clean, frontend builds; TS outlines match
naca.py to 1e-6. Not run: the real GNN on a reflex case (artifacts not fetched here).

**Next**: re-run any stored Q = 1 cases.

## 2026-12-23 · Sign-in and register pages

**Built**
- `components/auth/AuthShell.vue`: shared frame for Login and Register. AEROLAB brand top left
  (same mark as the workstation), headline and pitch, the four-step pipeline (parse, predict,
  gate, verify), form on the right; single column under 900 px.
- `components/auth/FlowHero.vue` + `lib/joukowski.ts`: the hero figure is real potential flow
  past a Joukowski airfoil at 6°, with Γ set by the Kutta condition. Streamlines are traced in
  the circle plane and mapped with z = ζ + 1/ζ; the surface is coloured by Cp in the
  workstation's upper/lower palette. Plain SVG, no WebGL on the account pages.
- Login/Register: labelled fields, autocomplete hints, Enter submits, accent button pinned (the
  Element Plus dark theme was overriding it with its blue). Fixed Register's account-name icon,
  which was passed as a string and never rendered.

**Checked**: `npm run build` (vue-tsc + vite) passes; screenshots at 1440 px and 390 px.

## 2026-12-23 · Phase 3: OpenFOAM solver check

**Built**
- `app/cfd/`: `mesh.py` generates a structured C-grid around any NACA airfoil and writes it as
  an OpenFOAM polyMesh (blockMesh diverged; equal near-wall heights on neighbouring grid lines
  keep wake cells orthogonal). `case.py` writes an AirfRANS-style simpleFoam case (SIMPLEC,
  k-omega SST, freestream BCs). `openfoam.py` runs checkMesh, potentialFoam, simpleFoam in
  segments until the 300-iteration means of Cl and Cd stop drifting, then stores fields and
  surface Cp like the surrogate's. `foam_io.py` reads ASCII fields, forceCoeffs, logs.
- Worker: `SOLVER=openfoam` stores the solver's result (`source = "openfoam"`), scores the
  surrogate's answer (`meta.surrogate_score`), marks drag validated for that case, and refuses a
  run that didn't settle. `Dockerfile.worker` on `opencfd/openfoam-run:2606`; compose uses it.
- Agent: `predict` queues solver checks for untrusted cases (up to 3 per request); the prompt
  says those numbers are the surrogate's until the check finishes.
- `scripts/validate_openfoam.py` and `scripts/gate_curve.py`. Decision 0018.

**Checked**: 142 tests pass plus the real OpenFOAM coarse test (run here in a chroot of the
OpenCFD image), ruff clean. Solver vs AirfRANS on the 20 test cases
(docs/validation/2026-12-23-openfoam-vs-airfrans.md): 17 settle, Cl error 0.004, Cd error 3%,
~3 min each on 4 cores; 3 refused (two near stall). Gate curve: today's thresholds send 35% to
the solver and catch 5 of 8 answers off by more than 0.1 (all 4 above 0.15); kept. Not run:
`docker compose up` with the new worker image (no Docker daemon here), real-LLM evals.

**Next**: T builds the worker image on the Mac and runs a doubtful case end to end. Open: stall
cases (finer leading edge or more iterations), CI job in the OpenFOAM image, recalibrating the
gate on scored solver runs.

## 2026-12-23 · Seed-ensemble trust gate, drag flag

**Built**
- `gnn.py`: `load_members` reads the export's seed ensemble (`members.json`).
- `GnnPredictor`: the 3 seeds run on the closest template's mesh and the answer is their mean;
  model.pt runs on the other two meshes. Signals `cl_seeds` and `cl_meshes`; `predict()` takes an
  exact airfoil for validation. Decision 0017.
- `trust.py`: `ensemble` is now the seed Cl spread (threshold 0.2, from the 200 AirfRANS test
  airfoils); the template spread became `mesh` (0.1). Physics limits recalibrated for this model
  (wall 0.04 U, upstream 0.09); Cd <= 0 left physics. New `trust.drag`, never validated yet.
- Agent: tool results carry the drag note once; the prompt asks to mention it whenever Cd or L/D
  is quoted or a choice rests on them. Evals: `drag` check on 7 prompts. UI: Cd and L/D muted,
  the note on hover.
- `scripts/validate_gnn.py` now runs the app's own path (predictor + gate).

- Prompt: four plain digits are a 4-digit code whatever the first digit, and the agent lets
  predict decide what's supported. gpt-6-luna had refused NACA 6420 as "6-series" (the one
  failure in T's eval run, 35/36); new eval `four-digit-starting-with-6`.

**Checked**: 127 tests pass, ruff clean, frontend builds. On the 20 exported cases
(docs/validation/2026-12-23-seed-gate-vs-cfd.md): 13 trusted at mean |Cl error| 0.060 (worst
0.136), 7 doubtful at 0.182 (worst 0.443), Spearman(seed spread, error) 0.77. Not run: real-LLM
evals (needs keys; the `drag` check is new, so run them).

**Next**: Phase 3, OpenFOAM on the doubtful cases, which also gives the first validated drag.

## 2026-12-23 · The forces-v2 GNN

**Built**
- `gnn.py`: `SurfaceEncoder`, the retrained model's shape context in NumPy (input standardisation,
  MLP, mean/max pooling, LayerNorm); `forward`/`predict` take the surface mask. Loads only when the
  checkpoint has one, so the old model still runs. Decision 0016.
- `predictor.py` and `scripts/validate_gnn.py` pass the surface mask.
- `morph.py`: the trailing-edge normal is its neighbours' bisector, as in AirfRANS. One point,
  but the shape context max-pools over the surface: it had doubled the Cl error on morphed meshes.
- `fetch_gnn_artifacts.py` defaults to the Hub's `forces-v2` branch.

**Checked**: 124 tests pass (new: NumPy encoder vs PyTorch to 1e-5; trailing-edge normal, which
fails without the fix), ruff clean. On the real model (docs/validation/2026-12-23-forces-v2-vs-cfd.md):
mean |Cl error| 0.094 (was 0.246; thin-airfoil 0.063), morphed meshes 0.106 = original meshes;
mean |Cd error| 0.0154 (was 0.0708), still 7/20 negative Cd. Template Cl spread now 0.01-0.04.

**Next**: seed members (`members/`) as the gate's ensemble signal, then recalibrate the gate's
thresholds for this model. Drag waits on airfrans-fno-gnn.

## 2026-12-18 · Phase 2: GNN surrogate and trust gate

**Built**
- `naca.py`: NACA 4- and 5-digit (incl. reflex) with AirfRANS's own formulas; checked against
  `airfrans.naca_generator` to 1e-15. `parse_naca` replaces `parse_naca4`.
- `gnn.py`: the GraphSAGE forward pass in NumPy/SciPy and a torch-free, restricted reader for
  `model.pt`. Matches PyTorch 2.10 + PyG 2.8.1 to 1e-7 (`tests/data/`). Decision 0013.
- `morph.py`: point clouds for any airfoil by morphing AirfRANS template meshes. Decision 0014.
- `forces.py`: Cl, Cd from surface pressure and a near-wall shear fit (split into pressure and
  friction parts). `fields.py`: fields on a 400x200 grid, `GET /api/cases/{id}/field`.
- `GnnPredictor` (now the default `PREDICTOR`), 3 template members per request, morphs cached.
- `trust.py`: verdict trusted / doubtful / out_of_envelope from envelope, airfoil family,
  novelty (calibrated on the 80 validation sims), template disagreement and physics checks.
  Stored on `cases.trust`; signals in `results.meta`. Decision 0015. No schema change.
- Agent: 5-digit airfoils, family range treated like the envelope (asks before predicting),
  every case row carries `trust_verdict`, and the answer must say when a case isn't trusted.
- Evals: 36 prompts (+ trust category; new `verdict` and `flags` checks).
- `scripts/fetch_gnn_artifacts.py`; Compose mounts `backend/artifacts` and a `fields` volume.

**Checked**: 121 tests pass, ruff clean. Synthetic 150k-point mesh: morph 1.7 s, k-NN graph
0.6 s, GNN 0.2 s, grid 1.5 s (4 cores). So a new airfoil takes ~8 s (3 members), later angles
of the same airfoil ~1-2 s.

**Checked on the real model** (`scripts/validate_gnn.py`, docs/validation/2026-12-18-gnn-vs-cfd.md):
- Outlines rebuilt from names fit 17 of 20 meshes to ~7e-8 chord; 3 with camber position near
  0 are off by ~1e-4 (names round to 3 decimals), so `template_fits` skips them.
- Normals: inward, as AirfRANS documents. Morph onto the same airfoil reproduces the GNN's
  answer on the original mesh. CFD Cl/Cd integrated from the stored solutions are physical.
- The GNN's own forces are poor: mean |Cl error| 0.25 vs 0.06 for thin-airfoil theory, and Cd
  often negative. Gate changes: physics limits from the model's 95th percentiles, Cd <= 0
  fails, new "baseline" check against thin-airfoil Cl. Template disagreement is ~0.001 in Cl.
- Real timing (180k points, 4 cores): ~6-8 s for a new airfoil, 0.7 s for another angle.

**Next**: decide with T how to get usable forces out of the surrogate (retrain with a
surface-weighted loss and a Cl/Cd metric, or report baseline numbers meanwhile); Phase 3.

## 2026-12-18 · Workstation frontend

**Built**
- New dark workstation view (`frontend/src/views/Studio.vue`, components in
  `src/components/studio/`): study/case tree, three.js field viewer (2D and 3D, Cp, |U|, Ux, Uy,
  νt, streamlines, probe readout), parameter sliders with the training range shaded, surface Cp
  and lift-curve charts, variant cards with change against a baseline, trust badges, and an
  agent panel that lists each tool call. Decision 0012.
- Frontend moved to TypeScript (`vue-tsc` in `npm run build`); API shapes in `src/types/api.ts`.
  Tutorial Home/Studies pages removed; account pages kept with a dark frame.
- Backend: each chat reply stores `meta.steps` (tool, args, ok) from the run's messages
  (`chat_service.tool_steps`), shown as the agent's step list.
- The field endpoint and trust verdicts come from the Phase 2 thread; until it merges, cases have
  no field and the viewer says so.

**Checked**: 84 backend tests pass, ruff clean; `npm run build` (type check + bundle) passes.
Screenshots taken with mocked API responses (panel-method fixture fields), not a live backend.

**Next**: try it against the Phase 2 GNN endpoint; code-split three.js/ECharts (bundle ~1.1 MB).

## 2026-12-17 · Keep tests and images out of Logfire

- New setting `LOGFIRE_SEND` (default true). `tests/conftest.py` sets it to false, so `pytest`
  never sends spans, even when `backend/.logfire/` exists after `logfire auth`.
  `test_tests_never_send_traces` fails without it.
- `.logfire` added to `backend/.dockerignore`, so local Logfire credentials are not copied into
  the Docker image. Containers send traces only with `LOGFIRE_TOKEN` in `backend/.env`.
- Checked: 84 tests pass, ruff clean.

## 2026-12-17 · Verify Logfire end to end, fix API startup crash

**Built**
- Connected the project to Logfire (EU, org `tingluz`, project `aero-lab-agent`); the SDK
  credential lives in `backend/.logfire/` (gitignored, mode 0600).
- Running the real service exposed a crash: `uvicorn app.main:app` failed at startup because
  Logfire 6.2's FastAPI patch can't handle FastAPI 0.168's `request=None` lifespan call.
  Added `_guard_lifespan_dependencies()` in `app/observability.py` and
  `test_app_starts_with_lifespan`. Decision 0011.

**Checked**: 83 tests pass, ruff clean. Ran uvicorn, sent `GET /health?marker=...`, and found
that span in Logfire (`aero-lab-api`, environment `local`).

**Note**: with `backend/.logfire/` present, local `pytest` runs also send spans (the
"no token, nothing sent" rule only holds on machines without the credential or in CI).

**Next**: exercise a chat turn to see the agent/tool spans from the real API; decide whether
tests should force `send_to_logfire=False`.

## 2026-12-17 · Logfire tracing

**Built**
- `app/observability.py`: `setup_tracing()` configures Logfire and instruments Pydantic AI and
  FastAPI. Called by the API (`aero-lab-api`), worker (`aero-lab-worker`) and evals
  (`aero-lab-evals`). New settings `LOGFIRE_TOKEN`, `LOGFIRE_ENVIRONMENT`. Decision 0010.
- Nothing is sent without a token, so tests and CI are unchanged.

**Checked**: 81 tests pass, ruff clean. A local run with Pydantic AI's TestModel produced spans
for the agent run and the `predict` tool call.

**Next**: SQL spans when the SQLAlchemy instrumentation supports 2.1.

## 2026-12-17 · Phase 1 surrogate-only agent

**Built**
- `app/llm.py`: `AGENT_MODEL="<provider>:<model>"` picks the LLM; adding a provider is one entry
  in `PROVIDER_KEYS`. Default `openai:gpt-6-luna` (T's choice). Decision 0006 updated.
- `app/agent/`: Pydantic AI agent with five typed tools (name study, check training range,
  predict a case or angle sweep, list cases, compare cases). Out-of-range predictions are
  refused in code until the user confirms. Decision 0007.
- Grounding: an output validator rejects answers with numbers no tool returned; after two
  retries the turn shows stored results instead. `report.py` computes L/D, differences, % change,
  best angle and lift slope.
- `messages` table (+ migration) and `POST /api/studies/{id}/chat`, `GET .../messages`. Each
  reply stores its tool calls, token use, latency and grounding result.
- Vue: chat panel with a per-reply results table, ECharts Cl-vs-alpha plot (hollow points =
  outside training range), "New chat" button. Login and page title no longer say "Lab
  Appointment System".
- Evals: 30 prompts, five checks, Wilson 95% intervals, `python -m evals.run` for real models.
  CI runs them with a scripted oracle (no LLM, no key). Decision 0008.
- Compose reads `backend/.env` (fixes T's "JWT_SECRET_KEY is missing"). `JWT_SECRET_KEY` must be
  32+ characters. Decision 0009.
- Pydantic AI's update check and banner are turned off (a server shouldn't phone home).

**Checked**
- 79 backend tests pass (SQLite), ruff clean, Alembic check clean, frontend builds.
- Ran API + front end with a scripted model and clicked through a chat in Chromium: sweep
  predicted, study renamed, table and plot drawn.
- **Not** checked: a real LLM (no key in this environment), Docker Compose (no Docker daemon).

**Found on the way**
- The grounding regex read "46.8 m/s" as 46.8 million. Fixed and tested.

**Next**
- T: run the evals on gpt-6-luna (and Claude once an Anthropic key is set); decide whether
  luna is good enough.
- `GnnPredictor` (airfrans-fno-gnn PR #5 is merged), then the CFD comparison.
- Logfire tracing; streaming replies.

**Open questions for T**
- None blocking.

## 2026-12-17 · Phase 0 scaffold

**Built**
- Imported the lab-agent scaffold (first commit, unchanged), then removed the lab-booking parts.
- New tables: `studies`, `cases`, `results`, `jobs`, with an Alembic migration.
- `POST /api/studies/{id}/cases` predicts a case and stores the result with an envelope check
  (inside or outside the AirfRANS training range). `POST /api/cases/{id}/verify` queues a solver job.
- `app/surrogate/`: `Predictor` interface, NACA 4-digit parser, `thin-airfoil` placeholder.
- `app/worker.py`: claims queued jobs; with no solver configured it fails them with a clear message.
- Vue: "Studies" page (create a study, predict cases, see Cl, Cd, L/D and trust, queue a CFD check).
- Docker Compose (PostgreSQL, API, worker), CI (ruff, pytest, frontend build).

**Fixed from the tutorial code**
- Admin-created users got the password `123` by default; now a password of 8+ characters is required.
- Users could set their own `role` and `status` through `PUT /api/user/me`; now they can't.
- `updateUserInfo` was imported by the profile page but didn't exist, so the frontend didn't build.
- Logout from the menu didn't clear the token; the error interceptor rejected an undefined value.

**Checked**
- 24 backend tests pass (SQLite). Migrations, API and worker run once by hand against PostgreSQL 16.
- Frontend builds. Docker Compose was **not** run (no Docker daemon where this was built).

**Next**
- Push to GitHub once the repo exists; open the PR.
- Phase 1: the agent (Pydantic AI, `AGENT_MODEL` setting, case schema, tools), chat panel.
- `GnnPredictor` once airfrans-fno-gnn PR #5 is merged.

**Open questions for T**
- None blocking. Review the decision records in `docs/decisions/`.
