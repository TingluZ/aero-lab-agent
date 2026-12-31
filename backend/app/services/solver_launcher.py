"""Start the solver worker when a run is queued (decision 0026).

In the cloud the worker is a Cloud Run job, not a process that polls. Queueing a run starts one
execution of it through the Cloud Run Admin API (`jobs.run`); the execution works through the
queue in drain mode and exits. One execution per queued run means runs queued close together
are solved side by side; the job table's row lock keeps two executions off the same run.

The API's own service account authenticates the call: on Cloud Run the metadata server hands
out its access token, and the account needs the Cloud Run Invoker role on the job. With
OPENFOAM_JOB unset (docker compose, tests) nothing is started: a worker is already polling.
"""

import json
import logging
import urllib.request

from app.config import settings

log = logging.getLogger(__name__)

TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
RUN_URL = "https://run.googleapis.com/v2/{job}:run"


class LaunchError(RuntimeError):
    pass


def _access_token() -> str:
    req = urllib.request.Request(TOKEN_URL, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=5) as res:  # noqa: S310 (fixed metadata host)
        return json.loads(res.read())["access_token"]


def _run_job(job: str) -> None:
    req = urllib.request.Request(
        RUN_URL.format(job=job),
        data=b"{}",
        method="POST",
        headers={
            "Authorization": f"Bearer {_access_token()}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as res:  # noqa: S310 (fixed https host)
        res.read()  # a long-running operation; the execution reports through the jobs table


def launch() -> None:
    """Start one worker execution, if this deployment has a worker job. Raises LaunchError
    when the job couldn't be started, so the caller can fail the run instead of leaving it
    queued with nothing to pick it up."""
    job = settings.OPENFOAM_JOB
    if not job:
        return
    try:
        _run_job(job)
    except Exception as exc:  # urllib raises HTTPError, URLError, timeouts
        detail = exc.read().decode(errors="replace")[:300] if hasattr(exc, "read") else str(exc)
        log.warning("could not start solver job %s: %s", job, detail)
        raise LaunchError(f"The solver could not be started ({type(exc).__name__}).") from exc
