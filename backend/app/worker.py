"""Background worker: takes queued documents from the database and processes them.

The queue is the documents table itself. SELECT ... FOR UPDATE SKIP LOCKED lets several
workers run at once (docker compose up --scale worker=3) without two of them taking
the same document. No extra service (Redis) is needed at this size.
"""
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Document
from app.pipeline import process_document

log = logging.getLogger("worker")


def claim_next(session) -> Document | None:
    stmt = (select(Document).where(Document.status == "queued")
            .order_by(Document.created_at).limit(1)
            .with_for_update(skip_locked=True))   # locked rows are skipped, not waited for
    doc = session.scalars(stmt).first()
    if doc:
        doc.status, doc.stage, doc.progress = "processing", "queued", 0
        doc.attempts += 1
        session.commit()  # releases the lock; status "processing" now keeps others away
    return doc


def process_next(llm=None) -> bool:
    """Process one document. Returns False when the queue is empty."""
    with SessionLocal() as session:
        doc = claim_next(session)
        if doc is None:
            return False
        log.info("Processing %s (%s)", doc.id, doc.filename)
        process_document(session, doc, llm)
        log.info("Finished %s: %s", doc.id, doc.status)
        return True


def requeue_stale() -> int:
    """Documents stuck in "processing" (the worker died) go back to the queue."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.stale_after_minutes)
    with SessionLocal() as session:
        result = session.execute(update(Document)
                                 .where(Document.status == "processing", Document.updated_at < cutoff)
                                 .values(status="queued", stage=None))
        session.commit()
        return result.rowcount


def run_forever(poll_seconds: float = 2.0) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    init_db()
    log.info("Worker started; requeued %d stale documents", requeue_stale())
    while True:
        try:
            if not process_next():
                time.sleep(poll_seconds)
        except Exception:
            log.exception("Worker loop error")
            time.sleep(poll_seconds)


if __name__ == "__main__":
    run_forever()
