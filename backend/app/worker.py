"""Solver worker: python -m app.worker

Polls the jobs table and runs each claimed job through a Solver. No solver is configured yet
(OpenFOAM arrives in phase 3), so jobs fail with a clear message instead of a made-up result.
"""

import logging
import time
from typing import Protocol

from app.database import SessionLocal
from app.models.case import Case, Result
from app.observability import setup_tracing
from app.services.job_service import claim_next_job, finish_job

log = logging.getLogger("worker")


class Solver(Protocol):
    name: str

    def solve(self, case: Case) -> Result: ...


class NotConfiguredSolver:
    name = "none"

    def solve(self, case: Case) -> Result:
        raise RuntimeError("No CFD solver is configured yet (OpenFOAM is planned for phase 3).")


def run_once(db, solver: Solver) -> bool:
    """Process at most one job. Returns False when the queue was empty."""
    job = claim_next_job(db)
    if job is None:
        return False
    try:
        result = solver.solve(job.case)
        job.case.results.append(result)
        finish_job(db, job)
    except Exception as exc:  # a failed run must never kill the worker
        log.warning("job %s failed: %s", job.id, exc)
        finish_job(db, job, error=str(exc))
    return True


def main(poll_seconds: float = 2.0) -> None:
    logging.basicConfig(level=logging.INFO)
    setup_tracing("aero-lab-worker")
    solver = NotConfiguredSolver()
    log.info("worker started, solver=%s", solver.name)
    while True:
        with SessionLocal() as db:
            if not run_once(db, solver):
                time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
