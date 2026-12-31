# 26. OpenFOAM runs as a Cloud Run job

Date: 2026-12-31 · Status: accepted

**Context.** The hosted demo (decision 0024) has no solver worker: locally the worker is a
container that polls the jobs table for ever, which on Cloud Run would mean paying for 4 vCPU
around the clock to serve a few runs a month. Accounts should be able to run OpenFOAM within
the limits of decision 0023 (3 a day each, 60 a month in all) and the $8 budget switch
(decision 0025). A run needs about 4 vCPU and a few GiB for 3 to 10 minutes.

**Options.** (1) An always-on worker service with minimum instances 1. (2) A Cloud Run job the
API starts when a run is queued, with the worker in a drain mode that exits once the queue is
empty. (3) A small VM started and stopped on demand. (4) Cloud Batch.

**Decision.** (2). `queue_verification` calls `solver_launcher.launch()`, which posts to the
Cloud Run Admin API's `jobs.run` with the API service account's token from the metadata server
(Cloud Run Invoker on the job; no SDK). Each queued run starts one execution; the claim's
`FOR UPDATE SKIP LOCKED` keeps executions off each other's runs. Because executions can overlap,
a worker in drain mode treats a running job as cut off only when its row hasn't changed for
`WORKER_STALE_MINUTES` (a live run writes progress every few seconds). If the job can't be
started, the run is marked failed at once rather than left queued. The job's disk is memory and
dies with it, so an unsettled run is archived as one `.tar.gz` in `OPENFOAM_ARCHIVE_DIR` on the
bucket and unpacked again on Continue. The worker replaces the run's cost estimate with its
duration at `COST_OPENFOAM_PER_S`. The GNN isn't needed in the worker image: scoring the
surrogate uses the result already stored.

**Why.** Billed only while a run is solved, and the first 240,000 vCPU-seconds of jobs each
month are free, so the 60-run cap costs about $3 at most at list price, usually nothing.
One execution per run is simpler than tracking whether one is already running (no extra
permissions to read executions, no race between a finishing execution and a new run), and costs
the same. A VM or Batch needs its own start/stop logic and more setup for the same result; an
always-on worker breaks the budget. Archives rather than running from the bucket mount: a
Cloud Storage FUSE mount handles one sequential write well and many small random writes badly.

**Not verified here.** Docker images can't be built in the development container (its proxy
blocks the base image registry), so the worker image, Open MPI in Cloud Run and the IAM steps
are checked on the first deployment (docs/deploy.md, step 9).
