# aero-lab-agent

An engineering agent for airfoil aerodynamics that answers with a fast neural surrogate when it
can be trusted, and sends the case to a CFD solver when it can't.

> Status: **phase 1**. A chat agent (Pydantic AI, OpenAI or Claude) that turns a request into
> surrogate predictions, asks back when inputs are missing or outside the training range, and
> answers with numbers that are checked against stored results. Predictions still come from a
> thin-airfoil-theory placeholder until the GNN surrogate from
> [airfrans-fno-gnn](https://github.com/TingluZ/airfrans-fno-gnn) is plugged in.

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

# Everything in Docker (PostgreSQL, API, worker), from the repo root
docker compose up --build            # API docs at http://localhost:8000/docs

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

## Ask the agent

Open **Studies → New chat** and ask, for example:

- "Lift curve of NACA 2412 from 0 to 10 degrees in steps of 2 at Re 3 million"
- "Compare NACA 2412 and 4412 at 4 degrees, 50 m/s. Which gives more lift and by how much?"
- "NACA 2412 at 20 degrees" (it asks for the speed, then warns that 20 degrees is outside the
  training range and asks before predicting)

The reply's table and the Cl-vs-alpha plot are built from stored results, and every number in
the reply's text is checked against them (`docs/decisions/0007`). The model is the
`AGENT_MODEL` setting, e.g. `openai:gpt-6-luna` or `anthropic:claude-sonnet-5-5`.

## Evals

30 prompts that check parsing, asking back, comparisons and grounding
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
| `backend/app/surrogate/` | `Predictor` interface, NACA parser, training-envelope check |
| `backend/app/agent/` | Agent, tools, grounding check, code-built report |
| `backend/app/llm.py` | `AGENT_MODEL` → model; the only place that knows providers |
| `backend/evals/` | Agent eval prompts, harness and runner |
| `backend/app/worker.py` | Solver queue worker |
| `backend/migrations/` | Alembic migrations |
| `frontend/` | Vue 3 + Element Plus |
| `docs/decisions/` | Why each technical choice was made |
| `docs/dev-log.md` | What changed each session |

## Credits

The login, user and upload scaffold started from a tutorial project
([lab-agent](https://github.com/TingluZ/lab-agent)); see `docs/decisions/0001`.
Training-range constants follow AirfRANS (Bonnet et al., 2022).
