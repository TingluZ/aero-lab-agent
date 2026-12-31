# aero-lab-agent

An engineering agent for airfoil aerodynamics that answers with a fast neural surrogate when it
can be trusted, and sends the case to a CFD solver when it can't.

> Status: **phase 3**. A chat agent (Pydantic AI, OpenAI or Claude) turns a request into
> predictions from the GraphSAGE surrogate of
> [airfrans-fno-gnn](https://github.com/TingluZ/airfrans-fno-gnn), run on any NACA 4- or 5-digit
> airfoil, as the mean of a 3-seed ensemble (forces-v3: a panel method's potential-flow pressure
> as input, a wall-shear output for friction; on the 200 AirfRANS test airfoils, through this
> app, Cl MAE 0.0085 and Cd within 4.4% of CFD at the median). A trust gate marks each answer
> trusted, doubtful or out of envelope, with reasons; drag counts as validated only in trusted
> cases. The agent says so, and numbers in its answers are checked against stored results.
> Cases the gate doesn't trust go to an OpenFOAM worker (simpleFoam, k-omega SST, the
> AirfRANS setup on a generated 68k-cell mesh: Cl within 0.004 and Cd within 3% of AirfRANS
> CFD), whose answer replaces the surrogate's and scores it.

## Why

Early aerodynamic design needs hundreds of flow evaluations. A RANS solve is trusted but slow; a
trained surrogate is fast but can be silently wrong outside its training data. This project
measures how many solver runs a calibrated "trust gate" can avoid while keeping answers within a
fixed error of CFD.

## Run it

```bash
# One settings file for Docker and non-Docker runs: backend/.env
cp backend/.env.example backend/.env
# then in backend/.env set JWT_SECRET_KEY (openssl rand -hex 32) and OPENAI_API_KEY

# The GNN's model files (public Hugging Face repo, ~90 MB, forces-v3 branch) -> backend/artifacts/airfrans-gnn
cd backend && uv run python scripts/fetch_gnn_artifacts.py && cd ..
# (or set PREDICTOR=thin-airfoil in backend/.env to run with the analytic baseline only)

# Everything in Docker (PostgreSQL, API, worker), from the repo root
docker compose up --build            # API docs at http://localhost:8000/docs
# (the worker image is OpenCFD's OpenFOAM v2606, amd64 or arm64; OPENFOAM_PROCS=4 by default.
#  An unsettled run can be continued from the CFD run tab; its state is in the cfd-runs volume)

# Front end (hot reload)
cd frontend && npm ci && npm run dev  # http://localhost:5173
```

Without Docker, the backend falls back to SQLite:

```bash
cd backend                            # uses backend/.env from above
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run python -m app.worker           # in a second terminal
uv run pytest
```

Sign-up is closed by default: set `SIGNUP_OPEN=true` in `backend/.env` for a local setup, or
create accounts with `uv run python scripts/create_user.py <username> [--admin]`. Hosting the
demo on Cloud Run, Supabase and Vercel: [docs/deploy.md](docs/deploy.md).

## Ask the agent

Open **Studies → New chat** and ask, for example:

- "Lift curve of NACA 2412 from 0 to 10 degrees in steps of 2 at Re 3 million"
- "Compare NACA 2412 and 4412 at 4 degrees, 50 m/s. Which gives more lift and by how much?"
- "NACA 2412 at 20 degrees" (it asks for the speed, then warns that 20 degrees is outside the
  training range and asks before predicting)

The reply's table and the Cl-vs-alpha plot are built from stored results, and every number in
the reply's text is checked against them (`docs/decisions/0007`). The model is the
`AGENT_MODEL` setting, e.g. `openai:gpt-6-luna` or `anthropic:claude-sonnet-5-5`.

## How a prediction is made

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
   theory below 10 deg (decisions 0015, 0017, 0022). Drag is validated where the case is trusted.

## Evals

36 prompts that check parsing, asking back, comparisons, grounding and trust verdicts
(`backend/evals/cases.yaml`, `docs/decisions/0008`). CI runs them with a scripted model; run them
against real models with your keys:

```bash
cd backend
uv run python -m evals.run -m openai:gpt-6-luna -m anthropic:claude-sonnet-5-5
```

## Layout

| Path | What |
| --- | --- |
| `backend/app/api/` | Routes: auth, users, files, studies and cases |
| `backend/app/models/` | Tables: users, studies, cases, results, jobs, messages |
| `backend/app/surrogate/` | `Predictor` interface, NACA geometry, mesh morph, GNN, forces, trust gate |
| `backend/app/agent/` | Agent, tools, grounding check, code-built report |
| `backend/app/llm.py` | `AGENT_MODEL` → model; the only place that knows providers |
| `backend/evals/` | Agent eval prompts, harness and runner |
| `backend/app/worker.py` | Solver queue worker: runs OpenFOAM, scores the surrogate |
| `backend/app/cfd/` | C-grid mesh, OpenFOAM case, runner, readers |
| `backend/migrations/` | Alembic migrations |
| `frontend/` | Vue 3 + Element Plus |
| `docs/decisions/` | Why each technical choice was made |
| `docs/dev-log.md` | What changed each session |

## Credits

The login, user and upload scaffold started from a tutorial project
([lab-agent](https://github.com/TingluZ/lab-agent)); see `docs/decisions/0001`.
Training-range constants follow AirfRANS (Bonnet et al., 2022).
