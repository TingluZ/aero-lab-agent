# 5. Solver queue = a jobs table and a polling worker

Date: 2026-12-17 · Status: accepted

**Options.** Celery or RQ with Redis; a cloud queue; a database table.

**Decision.** A `jobs` table. `python -m app.worker` claims the oldest queued job
(`FOR UPDATE SKIP LOCKED` on PostgreSQL), runs it through a `Solver`, and records the result.

**Why.** Solver runs take minutes, there are few of them, and the job state is needed in the
database anyway for the UI. No extra service to run or deploy.

**Now.** No solver is configured (OpenFOAM arrives in phase 3), so jobs fail with a clear message
rather than producing a made-up result.
