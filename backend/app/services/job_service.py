"""The solver queue is a table. A worker claims the oldest queued job and marks it running.

On PostgreSQL the claim uses SELECT ... FOR UPDATE SKIP LOCKED, so two workers never take the
same job. SQLite (tests) has no row locks and ignores it; tests run one worker.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.case import Job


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


def requeue_stale_jobs(db: Session, max_attempts: int = 3) -> list[Job]:
    """Jobs still marked running when a worker starts were cut off (container stopped, Mac
    asleep): queue them again, or fail them after max_attempts. Assumes one worker, as in
    docker compose; with several, a live worker's job would look stale too."""
    stale = list(db.execute(select(Job).where(Job.status == "running")).scalars())
    for job in stale:
        if job.attempts >= max_attempts:
            job.status = "failed"
            job.error = f"Stopped {job.attempts} times before finishing."
            job.case.status = "verify_failed"
        else:
            job.status = "queued"
            job.progress = None
    db.commit()
    return stale


def finish_job(db: Session, job: Job, *, error: str | None = None) -> None:
    job.status = "failed" if error else "done"
    job.error = error[:500] if error else None
    job.case.status = "verify_failed" if error else "verified"
    db.commit()
