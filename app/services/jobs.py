"""Minimal Postgres-backed job queue (SELECT ... FOR UPDATE SKIP LOCKED)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Job


class RetryLater(Exception):  # noqa: N818
    """Raise from a job handler to reschedule without counting a failed attempt."""

    def __init__(self, run_after: datetime, reason: str = ""):
        super().__init__(reason)
        self.run_after = run_after
        self.reason = reason


def enqueue(
    db: Session, kind: str, payload: dict[str, Any] | None = None, *,
    run_after: datetime | None = None, max_attempts: int = 5, commit: bool = True,
) -> Job:
    job = Job(kind=kind, payload=payload or {}, max_attempts=max_attempts)
    if run_after is not None:
        job.run_after = run_after
    db.add(job)
    if commit:
        db.commit()
    return job


def claim(db: Session, only: frozenset[str] | None = None, exclude: frozenset[str] | None = None) -> Job | None:
    stmt = select(Job).where(Job.status == "queued", Job.run_after <= func.now())
    if only:
        stmt = stmt.where(Job.kind.in_(only))
    if exclude:
        stmt = stmt.where(Job.kind.not_in(exclude))
    job = db.scalar(stmt.order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True))
    if job is None:
        db.rollback()
        return None
    job.status = "running"
    job.attempts += 1
    db.commit()
    return job


def complete(db: Session, job: Job) -> None:
    job.status = "done"
    job.last_error = None
    db.commit()


def fail(db: Session, job: Job, error: str) -> None:
    job.last_error = error[-4000:]
    if job.attempts >= job.max_attempts:
        job.status = "failed"
    else:
        job.status = "queued"
        job.run_after = datetime.now(UTC) + timedelta(seconds=30 * 2 ** job.attempts)
    db.commit()


def postpone(db: Session, job: Job, run_after: datetime, reason: str) -> None:
    job.status = "queued"
    job.attempts = max(0, job.attempts - 1)
    job.run_after = run_after
    job.last_error = reason
    db.commit()


def pending_exists(db: Session, kind: str, key: str, value: Any) -> bool:
    return bool(
        db.scalar(
            select(func.count(Job.id)).where(
                Job.kind == kind,
                Job.status.in_(["queued", "running"]),
                Job.payload[key].astext == str(value),
            )
        )
    )
