# Dev log

Newest first. One entry per working session: what changed, how it was checked, what's next.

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
