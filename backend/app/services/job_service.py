"""The solver queue is a table. A worker claims the oldest queued job and marks it running.

On PostgreSQL the claim uses SELECT ... FOR UPDATE SKIP LOCKED, so two workers never take the
same job. SQLite (tests) has no row locks and ignores it; tests run one worker.
"""

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.case import Job

ARCHIVE_SUFFIX = ".tar.gz"  # an archived run state: <state>.tar.gz


def claim_next_job(db: Session) -> Job | None:
    stmt = (
        select(Job)
        .where(Job.status == "queued")
        .order_by(Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    db.commit()
    db.refresh(job)
    return job


def requeue_stale_jobs(
    db: Session, max_attempts: int = 3, *, idle_for: timedelta | None = None
) -> list[Job]:
    """Jobs still marked running when a worker starts were cut off (container stopped, Mac
    asleep): queue them again, or fail them after max_attempts.

    Without `idle_for`, every running job counts: right for one worker (docker compose). Where
    several workers can run at once (one Cloud Run job execution per queued run), only jobs
    whose row hasn't changed for `idle_for` count, since a live run writes its progress every
    few seconds."""
    stmt = select(Job).where(Job.status == "running")
    if idle_for is not None:
        stmt = stmt.where(Job.update_time < datetime.now(UTC) - idle_for)
    stale = list(db.execute(stmt).scalars())
    for job in stale:
        if job.attempts >= max_attempts:
            job.status = "failed"
            job.error = f"Stopped {job.attempts} times before finishing."
            job.case.status = "verify_failed"
        else:
            job.status = "queued"
            if job.saved_state is None:  # a continued run resumes, so its curves still hold
                job.progress = None
    db.commit()
    return stale


def prune_saved_states(db: Session, keep_dir: Path, limit: int) -> None:
    """Delete solver states nobody can continue: from a run that is no longer its case's newest,
    beyond the `limit` newest, or whose job is gone (study deleted). A queued job's state stays:
    it is about to be resumed. Run by the worker, the only one that sees the files.
    `keep_dir` holds either the run directories or their archives (`<state>.tar.gz`)."""
    holders = db.execute(
        select(Job).where(Job.saved_state.is_not(None)).order_by(Job.id.desc())
    ).scalars()
    kept: set[str] = set()
    idle = 0
    for job in holders:
        if job.status in ("queued", "running"):
            kept.add(job.saved_state)
            continue
        idle += 1
        if job.id == job.case.jobs[-1].id and idle <= limit:
            kept.add(job.saved_state)
        else:
            job.saved_state = None
    db.commit()
    if keep_dir.is_dir():
        for path in keep_dir.iterdir():
            if path.name.removesuffix(ARCHIVE_SUFFIX) not in kept:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)


def finish_job(db: Session, job: Job, *, error: str | None = None) -> None:
    job.status = "failed" if error else "done"
    job.error = error[:500] if error else None
    job.case.status = "verify_failed" if error else "verified"
    db.commit()
