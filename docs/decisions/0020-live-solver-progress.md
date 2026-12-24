# 0020 · Live solver progress: log monitor, job row, polling

## Context

An OpenFOAM check takes minutes (about 3 on 4 cores, longer on a laptop, up to the 3000-iteration
cap near stall). The UI showed "CFD queued" until it ended and never said when a run failed, so a
user could not tell a slow run from a dead one. Two of T's first runs failed (did not settle) with
no sign in the app.

## Options

**Where the residuals come from**
1. Parse simpleFoam's log while it is written (`Solving for Ux, Initial residual = ...`).
2. Add OpenFOAM's `solverInfo` function object and read its `.dat` file.

**How the browser learns about it**
1. Poll the case list every few seconds while a job is open.
2. Server-sent events or a WebSocket pushed from the worker.

**Where progress lives**
1. A JSON column on `jobs`, overwritten by the worker every few seconds.
2. A separate table of progress rows, or Redis.

## Decision

Log parsing (1), polling (1), a `jobs.progress` column (1).

- `app/cfd/monitor.py` reads only the new part of `log.simpleFoam` at each poll and the
  forceCoeffs table, keeps one row per iteration, and thins each history to 400 points. The
  runner now streams each command's output to its log file (`Popen`) instead of capturing it at
  the end, and calls the worker back every `poll_seconds` (3 s).
- The worker commits the snapshot to `jobs.progress` and keeps it after the run, marked `done`
  or `failed`, so a failed run still shows the curves that explain it.
- Case lists carry the summary (stage, iteration, cap, drift); `GET /cases/{id}/convergence`
  serves the histories, so the list stays small.
- The Studio polls every 3 s only while a job in the open study is queued or running.

## Why

- The log already holds every residual, works on every OpenFOAM version, and needs no case
  change; `solverInfo` would be one more output file format to read, for the same numbers.
- The API and worker are separate processes that already share PostgreSQL. Polling a row is a
  few hundred bytes every 3 s for one user, needs no broker, and survives an API restart; push
  would need a channel from the worker (Postgres LISTEN/NOTIFY or Redis) and reconnection logic
  in the browser. Worth revisiting if many users watch runs at once.
- One JSON column, overwritten, is bounded (about 20 kB at most) and needs no cleanup.

Also: a worker that starts and finds jobs still `running` re-queues them (up to 3 attempts),
since the previous worker was stopped mid-run. This assumes one worker, as in docker compose.
