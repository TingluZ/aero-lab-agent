# aero-lab-agent

An engineering agent for airfoil aerodynamics that answers with a fast neural surrogate when it
can be trusted, and sends the case to a CFD solver when it can't.

> Status: **phase 0**. API, database, studies and cases, a solver job queue, and a Vue front end.
> Predictions come from a thin-airfoil-theory placeholder until the GNN surrogate from
> [airfrans-fno-gnn](https://github.com/TingluZ/airfrans-fno-gnn) is plugged in. No LLM yet.

## Why

Early aerodynamic design needs hundreds of flow evaluations. A RANS solve is trusted but slow; a
trained surrogate is fast but can be silently wrong outside its training data. This project
measures how many solver runs a calibrated "trust gate" can avoid while keeping answers within a
fixed error of CFD.

## Run it

```bash
# One settings file for Docker and non-Docker runs: backend/.env
cp backend/.env.example backend/.env
# then set JWT_SECRET_KEY in it, e.g. python3 -c 'import secrets; print(secrets.token_urlsafe(32))'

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

## Layout

| Path | What |
| --- | --- |
| `backend/app/api/` | Routes: auth, users, files, studies and cases |
| `backend/app/models/` | Tables: users, studies, cases, results, jobs |
| `backend/app/surrogate/` | `Predictor` interface, NACA parser, training-envelope check |
| `backend/app/worker.py` | Solver queue worker |
| `backend/migrations/` | Alembic migrations |
| `frontend/` | Vue 3 + Element Plus |
| `docs/decisions/` | Why each technical choice was made |
| `docs/dev-log.md` | What changed each session |

## Credits

The login, user and upload scaffold started from a tutorial project
([lab-agent](https://github.com/TingluZ/lab-agent)); see `docs/decisions/0001`.
Training-range constants follow AirfRANS (Bonnet et al., 2022).
