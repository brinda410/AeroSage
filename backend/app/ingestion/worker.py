"""Ingestion worker. Run with `python -m app.ingestion.worker`."""
from __future__ import annotations

import ctypes
import gc
import logging
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging, log
from app.db.models import DocumentVersion, VersionStatus
from app.db.session import get_sessionmaker
from app.ingestion.pipeline import backfill_embeddings, process_version

logger = logging.getLogger("aerosage.worker")
INTERRUPTED = "Processing was interrupted (the worker stopped mid-job) too many times. Retry, or delete and re-upload."


def lease() -> timedelta:
    return timedelta(minutes=get_settings().worker_lease_minutes)


def claim_next(db: Session) -> DocumentVersion | None:
    now = datetime.now(UTC)
    stmt = (
        select(DocumentVersion)
        .where(
            DocumentVersion.attempts < get_settings().worker_max_attempts,
            or_(
                DocumentVersion.status == VersionStatus.queued,
                (DocumentVersion.status == VersionStatus.processing)
                & (or_(DocumentVersion.locked_at.is_(None), DocumentVersion.locked_at < now - lease())),
            ),
        )
        .order_by(DocumentVersion.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    version = db.scalar(stmt)
    if version:
        version.status, version.locked_at = VersionStatus.processing, now
        version.attempts += 1
        db.commit()
    return version


def reclaim_orphans(db: Session, started: datetime) -> int:
    """At startup, jobs left in `processing` by a previous run of this worker (a restart or a crash) are put back
    in the queue right away instead of waiting out the lease. Only safe with one worker, which is how AEROSAGE is
    deployed; turn it off with AEROSAGE_WORKER_RECLAIM_ON_START=false when running several."""
    orphaned = (DocumentVersion.status == VersionStatus.processing) & or_(
        DocumentVersion.locked_at.is_(None), DocumentVersion.locked_at < started)
    out_of_tries = DocumentVersion.attempts >= get_settings().worker_max_attempts
    db.execute(update(DocumentVersion).where(orphaned, out_of_tries)
               .values(status=VersionStatus.failed, error=INTERRUPTED, locked_at=None))
    result = db.execute(update(DocumentVersion).where(orphaned, ~out_of_tries)
                        .values(status=VersionStatus.queued, locked_at=None))
    db.commit()
    if result.rowcount:
        log(logger, "orphaned jobs requeued", logging.WARNING, count=result.rowcount)
    return result.rowcount


def reap_stalled(db: Session) -> int:
    """Marks interrupted jobs that have used up their attempts as failed, so they can be retried or deleted."""
    now = datetime.now(UTC)
    result = db.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.status == VersionStatus.processing,
            DocumentVersion.attempts >= get_settings().worker_max_attempts,
            or_(DocumentVersion.locked_at.is_(None), DocumentVersion.locked_at < now - lease()),
        )
        .values(status=VersionStatus.failed, error=INTERRUPTED, locked_at=None)
    )
    db.commit()
    if result.rowcount:
        log(logger, "interrupted versions marked failed", logging.WARNING, count=result.rowcount)
    return result.rowcount


@contextmanager
def heartbeat(version_id):
    """Keeps `locked_at` fresh while a long job runs, so the lease only expires when the worker is gone."""
    stop = threading.Event()
    SessionLocal = get_sessionmaker()
    every = max(lease().total_seconds() / 3, 0.1)

    def beat() -> None:
        while not stop.wait(every):
            try:
                with SessionLocal() as db:
                    db.execute(update(DocumentVersion)
                               .where(DocumentVersion.id == version_id,
                                      DocumentVersion.status == VersionStatus.processing)
                               .values(locked_at=datetime.now(UTC)))
                    db.commit()
            except Exception:
                logger.exception("heartbeat failed")

    t = threading.Thread(target=beat, name="aerosage-heartbeat", daemon=True)
    t.start()
    try:
        yield
    finally:
        stop.set()
        t.join(timeout=5)


def release_memory() -> None:
    """Hands freed memory back to the OS after a job, so one big PDF doesn't keep the process at its peak."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):  # not glibc (macOS, Alpine); nothing to trim
        pass


def run_once(db: Session) -> bool:
    version = claim_next(db)
    if not version:
        return False
    version_id = version.id
    try:
        with heartbeat(version_id):
            process_version(db, version)
        db.expunge_all()  # drop the pages and chunks the session still holds
    except Exception as e:  # recorded on the version, never lost
        db.rollback()
        db.expunge_all()  # re-read from the database; the version may have been deleted meanwhile
        version = db.get(DocumentVersion, version_id)
        if version is None:  # deleted while it was being processed
            return True
        max_attempts = get_settings().worker_max_attempts
        version.status = VersionStatus.failed if version.attempts >= max_attempts else VersionStatus.queued
        version.error = f"{type(e).__name__}: {e}"[:2000]
        version.locked_at = None
        db.commit()
        log(logger, "version failed", logging.WARNING, version_id=str(version.id), attempt=version.attempts,
            error=version.error)
    finally:
        release_memory()
    return True


def loop(stop: threading.Event | None = None) -> None:
    """Processes queued versions until `stop` is set (never, when run as its own process)."""
    log(logger, "worker started")
    stop = stop or threading.Event()
    SessionLocal = get_sessionmaker()
    if get_settings().worker_reclaim_on_start:
        try:
            with SessionLocal() as db:
                reclaim_orphans(db, datetime.now(UTC))
        except Exception:
            logger.exception("could not requeue orphaned jobs")
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                reap_stalled(db)
                busy = run_once(db) or backfill_embeddings(db)
        except Exception:  # e.g. the database restarting; keep the loop alive
            logger.exception("worker iteration failed")
            busy = False
        if not busy:
            stop.wait(get_settings().worker_poll_seconds)


def main() -> None:
    configure_logging()
    loop()


if __name__ == "__main__":
    main()
