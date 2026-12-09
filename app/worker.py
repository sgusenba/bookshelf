"""Background worker: processes photo uploads, Gemini fallbacks, deferred lookups, housekeeping.

``bookshelf-worker --queue vision`` runs only the slow local-model jobs, so they never hold up uploads.
"""

from __future__ import annotations

import argparse
import logging
import signal
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import session_factory
from app.models import Job, MetadataCache, ScanUpload
from app.recognition import local_vlm, pipeline
from app.recognition.gemini import QuotaExhausted
from app.services import files, jobs

log = logging.getLogger("bookshelf.worker")

HANDLERS: dict[str, Callable[[Session, dict], None]] = {
    "process_upload": lambda db, p: pipeline.process_upload(db, p["upload_id"]),
    "gemini_detection": lambda db, p: pipeline.gemini_detection(db, p["detection_id"], p.get("manual", False)),
    "refresh_metadata": lambda db, p: pipeline.refresh_metadata(db, p["book_id"]),
    "local_detection": lambda db, p: pipeline.local_detection(db, p["detection_id"], p.get("manual", False)),
    "local_pull": lambda db, p: local_vlm.pull(p["model"]),
}
VISION_KINDS = frozenset({"local_detection", "local_pull"})


def cleanup(db: Session) -> dict[str, int]:
    """Delete processed scan photos after the retention period, plus old jobs and cache entries."""
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(days=settings.scan_retention_days)
    removed = 0
    uploads = db.scalars(
        select(ScanUpload).where(ScanUpload.created_at < cutoff, ScanUpload.status.in_(["done", "failed"]))
    ).all()
    for upload in uploads:
        if any(d.status in pipeline.OPEN_STATUSES for d in upload.detections):
            continue
        for det in upload.detections:
            files.delete_file(det.crop_path)
        files.delete_file(upload.image_path)
        db.delete(upload)
        removed += 1
    db.execute(delete(Job).where(Job.status == "done", Job.updated_at < datetime.now(UTC) - timedelta(days=7)))
    db.execute(delete(MetadataCache).where(MetadataCache.fetched_at < datetime.now(UTC) - timedelta(days=90)))
    db.commit()
    return {"uploads_removed": removed}


def run_job(db: Session, job: Job) -> None:
    handler = HANDLERS.get(job.kind)
    if handler is None:
        jobs.fail(db, job, f"unknown job kind {job.kind}")
        return
    job_id = job.id
    try:
        handler(db, job.payload)
        jobs.complete(db, db.get(Job, job_id))
    except QuotaExhausted as exc:
        db.rollback()
        jobs.postpone(db, db.get(Job, job_id), exc.retry_at, str(exc))
        log.info("job %s postponed until %s: %s", job_id, exc.retry_at, exc)
    except jobs.RetryLater as exc:
        db.rollback()
        jobs.postpone(db, db.get(Job, job_id), exc.run_after, exc.reason)
    except Exception as exc:
        db.rollback()
        job = db.get(Job, job_id)
        log.warning("job %s (%s) failed: %s", job_id, job.kind, exc)
        jobs.fail(db, job, traceback.format_exc())
        if job.kind == "process_upload":
            upload = db.get(ScanUpload, job.payload.get("upload_id"))
            if upload is not None:
                upload.status = "failed" if job.status == "failed" else "queued"
                upload.error = str(exc)[:500]
                db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(prog="bookshelf-worker")
    parser.add_argument("--queue", choices=["main", "vision"], default="main",
                        help="main: uploads, lookups, Gemini, cleanup; vision: the local model (slow)")
    queue = parser.parse_args().queue
    only, exclude = (VISION_KINDS, None) if queue == "vision" else (None, VISION_KINDS)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stopping = False

    def stop(*_args) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    make_session = session_factory()
    last_cleanup = 0.0
    log.info("worker started (queue %s)", queue)
    while not stopping:
        try:
            with make_session() as db:
                if queue == "main" and time.monotonic() - last_cleanup > 3600:
                    log.info("cleanup: %s", cleanup(db))
                    last_cleanup = time.monotonic()
                job = jobs.claim(db, only=only, exclude=exclude)
                if job is None:
                    time.sleep(2)
                    continue
                log.info("running job %s (%s)", job.id, job.kind)
                run_job(db, job)
        except Exception:
            log.exception("worker loop error")
            time.sleep(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
