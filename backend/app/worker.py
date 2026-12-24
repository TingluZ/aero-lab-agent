"""Solver worker: python -m app.worker

Polls the jobs table and runs each claimed job through a Solver. With SOLVER=openfoam (the
worker container, backend/Dockerfile.worker) that is OpenFOAM's simpleFoam on a generated
C-grid (app/cfd); with SOLVER=none jobs fail with a clear message instead of a made-up result.

A solver result is stored next to the surrogate's (source "openfoam"), so the case's newest
result, which every report reads, becomes the solver's. It also scores the surrogate: the
errors go in the result's meta and a summary on case.trust["solver"], which is what the gate's
calibration (scripts/gate_curve.py) and the UI read.
"""

import logging
import time
from collections.abc import Callable
from typing import Protocol

import logfire

from app.config import settings
from app.database import SessionLocal
from app.models.case import Case, Result
from app.observability import setup_tracing
from app.services.job_service import claim_next_job, finish_job, requeue_stale_jobs
from app.surrogate.naca import parse_naca

log = logging.getLogger("worker")

SOLVER_SOURCES = ("openfoam",)


class Solver(Protocol):
    name: str

    def solve(self, case: Case, progress: Callable[[dict], None] | None = None) -> Result: ...


class NotConfiguredSolver:
    name = "none"

    def solve(self, case: Case, progress: Callable[[dict], None] | None = None) -> Result:
        raise RuntimeError(
            "No CFD solver is configured: run the worker with SOLVER=openfoam "
            "(docker compose does this in the worker container)."
        )


class OpenFoamSolver:
    name = "openfoam"

    def __init__(self, runner=None, fields_dir=None):
        from app.cfd.mesh import LEVELS
        from app.cfd.openfoam import OpenFoamRunner

        self.runner = runner or OpenFoamRunner(
            bashrc=settings.OPENFOAM_BASHRC,
            prefix=settings.OPENFOAM_PREFIX,
            procs=settings.OPENFOAM_PROCS,
            level=LEVELS[settings.OPENFOAM_MESH],
            iterations=settings.OPENFOAM_ITERATIONS,
            work_dir=settings.OPENFOAM_WORK_DIR,
        )
        self.fields_dir = fields_dir or settings.FIELDS_DIR

    def solve(self, case: Case, progress: Callable[[dict], None] | None = None) -> Result:
        run = self.runner.run(
            parse_naca(case.airfoil),
            case.aoa_deg,
            case.u_inf,
            fields_dir=self.fields_dir,
            progress=progress,
        )
        if not run.converged:
            raise RuntimeError(
                f"simpleFoam did not settle in {run.meta['iterations']} iterations "
                f"(mean Cl still moving by {run.meta['cl_drift']:.3f}); no result stored."
            )
        return Result(
            source="openfoam", cl=run.cl, cd=run.cd, fields_path=run.fields_path, meta=run.meta
        )


def get_solver(name: str) -> Solver:
    if name == "openfoam":
        return OpenFoamSolver()
    if name == "none":
        return NotConfiguredSolver()
    raise ValueError(f"Unknown SOLVER {name!r}: use 'openfoam' or 'none'.")


BAD_CL_ERROR = 0.1  # |Cl| error above which a surrogate answer counts as bad


def score_surrogate(case: Case, solved: Result) -> dict:
    """How far the surrogate's answer was from the solver's, and whether the gate called it.

    A surrogate answer counts as bad when its lift is off by more than BAD_CL_ERROR (the
    design doc's error budget, in Cl rather than percent so small lifts near zero don't
    count as huge relative errors)."""
    surrogate = next((r for r in case.results if r.source not in SOLVER_SOURCES), None)
    if surrogate is None:
        return {}
    cl_error = surrogate.cl - solved.cl
    cd_error = surrogate.cd - solved.cd
    verdict = case.trust.get("verdict")
    bad = abs(cl_error) > BAD_CL_ERROR
    return {
        "surrogate": surrogate.source,
        "cl_error": cl_error,
        "cd_error": cd_error,
        "cl_error_pct": 100 * cl_error / solved.cl if solved.cl else None,
        "bad": bad,
        "gate_verdict": verdict,
        # the gate was right when it trusted a good answer or doubted a bad one
        "gate_right": (verdict == "trusted") != bad if verdict else None,
    }


def run_once(db, solver: Solver) -> bool:
    """Process at most one job. Returns False when the queue was empty."""
    job = claim_next_job(db)
    if job is None:
        return False
    case = job.case
    started = time.perf_counter()

    def report(snapshot: dict) -> None:
        # Commit each snapshot so the API (another process) sees it while the run goes on.
        # Nothing else is pending in this session during a solve, so the commit is just this.
        job.progress = snapshot
        db.commit()

    with logfire.span(
        "openfoam check {airfoil} α={aoa_deg}° {u_inf} m/s",
        job_id=job.id,
        case_id=case.id,
        airfoil=case.airfoil,
        aoa_deg=case.aoa_deg,
        u_inf=case.u_inf,
        gate_verdict=case.trust.get("verdict"),
        solver=solver.name,
    ) as span:
        try:
            result = solver.solve(case, progress=report)
            score = score_surrogate(case, result)
            result.meta = {**result.meta, "surrogate_score": score}
            case.results.append(result)
            case.trust = {
                **case.trust,
                "solver": {"source": result.source, "cl": result.cl, "cd": result.cd, **score},
                # the reported Cd is now the solver's: no longer an unvalidated surrogate drag
                "drag": {"validated": True, "detail": "Cd from the OpenFOAM check."},
            }
            job.progress = {**(job.progress or {}), "stage": "done"}
            finish_job(db, job)
            span.set_attributes(
                {
                    "outcome": "done",
                    "cl": result.cl,
                    "cd": result.cd,
                    "iterations": result.meta.get("iterations"),
                    "wall_time_s": result.meta.get("wall_time_s"),
                    "cl_drift": result.meta.get("cl_drift"),
                    "surrogate_cl_error": score.get("cl_error"),
                    "surrogate_bad": score.get("bad"),
                    "gate_right": score.get("gate_right"),
                }
            )
            log.info(
                "job %s done in %.0f s: Cl %.3f Cd %.4f",
                job.id,
                time.perf_counter() - started,
                result.cl,
                result.cd,
            )
        except Exception as exc:  # a failed run must never kill the worker
            db.rollback()
            log.warning("job %s failed: %s", job.id, exc)
            # keep the last snapshot: its curves show why the run failed
            job.progress = {**(job.progress or {}), "stage": "failed"}
            finish_job(db, job, error=str(exc))
            span.set_attributes({"outcome": "failed", "error": str(exc)[:500]})
            span.set_level("warn")
    return True


def main(poll_seconds: float = 2.0) -> None:
    logging.basicConfig(level=logging.INFO)
    setup_tracing("aero-lab-worker")
    solver = get_solver(settings.SOLVER)
    log.info("worker started, solver=%s", solver.name)
    with SessionLocal() as db:
        for job in requeue_stale_jobs(db):
            log.warning("job %s was left running by a stopped worker: queued again", job.id)
    while True:
        with SessionLocal() as db:
            if not run_once(db, solver):
                time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
