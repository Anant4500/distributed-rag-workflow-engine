"""The life of an ingestion job: queue, claim, process, then finish, retry or fail.

A queue message can be lost, or delivered twice, and a worker can die at any moment. So the
message only says "look at job X"; the `ingestion_jobs` row decides what really happens:

- A worker must CLAIM the job first. A second delivery finds it already claimed and stops.
- While working it keeps moving `due_at` into the future (a heartbeat).
- A sweep regularly resends jobs whose `due_at` has passed: lost messages, retries whose waiting
  time is over, and jobs of dead workers all recover in this one way.
- Results are saved in one transaction, and only if this worker still holds the job. Old chunks
  are replaced, never added to, so running a job twice gives the same result as once.

Functions that lock rows always lock the document before the job, so they cannot deadlock.
"""

import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_sessionmaker, tenant_session
from app.models import Document, DocumentChunk, DocumentStatus, IngestionJob, JobStatus
from app.services.embeddings import Embedder
from app.services.storage import DocumentStorage
from app.services.text_processing import (
    CHUNKER_VERSION,
    UnprocessableDocumentError,
    chunk_pages,
    extract_pages,
    texts_to_embed,
)

logger = logging.getLogger(__name__)

TASK_NAME = "ingestion.process_document"

MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=2)  # a worker that is silent for this long is considered dead
HEARTBEAT_SECONDS = 20
MESSAGE_GRACE = timedelta(minutes=2)  # how long to wait before assuming a message was lost

# Safe texts for users. Technical details stay in the server logs.
ERROR_MESSAGES = {
    "no_text": "No text was found. Scanned documents are not supported yet.",
    "password_protected": "This PDF is protected with a password.",
    "unreadable_file": "This file is damaged or could not be read.",
    "too_long": "This document is too long to process.",
    "file_missing": "The stored file is missing. Please delete the document and upload it again.",
    "timed_out": "Processing took too long.",
    "processing_failed": "Something went wrong while processing this document. Please try again.",
}


def index_version() -> str:
    """What produced a document's chunks: "<embedding model>|<chunker>"."""
    return f"{get_settings().embedding_model}|{CHUNKER_VERSION}"


class JobLostError(Exception):
    """This worker no longer holds the job (deleted, or taken over), so its work is useless."""


def _now() -> datetime:
    return datetime.now(UTC)


# --- Queueing -------------------------------------------------------------------------------------


def create_job(db: Session, document: Document) -> IngestionJob:
    """Add a job to the caller's transaction. Call `send_job` after that commits."""
    job = IngestionJob(
        organization_id=document.organization_id,
        document_id=document.id,
        due_at=_now() + MESSAGE_GRACE,
    )
    db.add(job)
    db.flush()
    return job


def send_job(organization_id: UUID, job_id: UUID) -> None:
    """Tell a worker about a committed job.

    Never fails the request: if Redis is down, the job is safe in PostgreSQL and the sweep
    sends it later.
    """
    from worker.celery_app import celery_app

    try:
        celery_app.send_task(TASK_NAME, args=[str(organization_id), str(job_id)], retry=False)
    except Exception:
        logger.exception("could not queue job; the sweep will", extra={"job_id": job_id})


def requeue_overdue_jobs(max_jobs: int = 100) -> int:
    """Resend unfinished jobs whose `due_at` has passed (see migration 0004 for the function)."""
    with get_sessionmaker()() as db:
        rows = db.execute(
            text("SELECT job_id, organization_id FROM app_requeue_overdue_jobs(:max_jobs)"),
            {"max_jobs": max_jobs},
        ).all()
        db.commit()
    for job_id, organization_id in rows:
        logger.info("requeued overdue job", extra={"job_id": job_id})
        send_job(organization_id, job_id)
    return len(rows)


# --- Processing -----------------------------------------------------------------------------------


def process_job(
    organization_id: UUID,
    job_id: UUID,
    storage: DocumentStorage,
    load_embedder: Callable[[], Embedder],
) -> None:
    """Run one job. Safe to call any number of times, and by several workers at once.

    The model is loaded inside the attempt, so a loading problem counts as a failed attempt.
    """
    claim = _claim(organization_id, job_id)
    if claim is None:
        return
    started = time.perf_counter()
    try:
        chunk_count = claim.run(storage, load_embedder)
    except JobLostError:
        logger.warning("job was deleted or taken over; result discarded", extra=claim.log)
    except UnprocessableDocumentError as exc:
        logger.info("document cannot be processed", extra={**claim.log, "error_code": exc.code})
        claim.fail(exc.code)
    except SoftTimeLimitExceeded:
        logger.error("job timed out", extra=claim.log)
        claim.fail("timed_out")
    except Exception:
        # Storage down, database restarted, or a bug. Often temporary, so try again later.
        logger.exception("attempt failed", extra=claim.log)
        claim.retry_later_or_fail()
    else:
        seconds = round(time.perf_counter() - started, 2)
        logger.info(
            "document processed", extra={**claim.log, "chunks": chunk_count, "seconds": seconds}
        )


def _lock_document_and_job(
    db: Session, job_id: UUID
) -> tuple[Document, IngestionJob] | tuple[None, None]:
    document = db.scalar(
        select(Document)
        .where(
            Document.id
            == select(IngestionJob.document_id).where(IngestionJob.id == job_id).scalar_subquery()
        )
        .with_for_update()
    )
    if document is None:
        return None, None
    job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id).with_for_update())
    return (document, job) if job else (None, None)


def _claim(organization_id: UUID, job_id: UUID) -> "_Claim | None":
    """Take the job, or return None if there is nothing to do."""
    log = {"job_id": job_id, "organization_id": organization_id}
    with tenant_session(organization_id) as db:
        document, job = _lock_document_and_job(db, job_id)
        if document is None or job is None:
            logger.info("job no longer exists", extra=log)
            return None
        if job.status != JobStatus.QUEUED:
            logger.info("duplicate delivery ignored", extra={**log, "status": job.status})
            return None
        if job.attempts >= MAX_ATTEMPTS:
            # Only possible if workers kept dying on it: the document may exhaust their memory.
            _set_failed(document, job, "processing_failed")
            db.commit()
            logger.error("giving up on job", extra=log)
            return None
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.started_at = _now()
        job.due_at = _now() + LEASE
        document.status = DocumentStatus.PROCESSING
        db.commit()
        return _Claim(document, job)


def _set_failed(document: Document, job: IngestionJob, code: str) -> None:
    job.status = JobStatus.FAILED
    job.error_code = code
    job.completed_at = _now()
    # If it was processed before, its old chunks are still complete: they are only ever replaced
    # together with a success. So it stays usable, and the error tells that the new attempt failed.
    document.status = DocumentStatus.READY if document.index_version else DocumentStatus.FAILED
    document.error_code = code


class _Claim:
    """One worker's attempt at one job.

    The attempt number works as a ticket: if the job was taken over in the meantime, the number
    in the database is different, and this worker may no longer write anything.
    """

    def __init__(self, document: Document, job: IngestionJob) -> None:
        self.organization_id = document.organization_id
        self.document_id = document.id
        self.storage_key = document.storage_key
        self.mime_type = document.mime_type
        self.job_id = job.id
        self.attempt = job.attempts
        self._renewed_at = time.monotonic()
        self.log = {"job_id": job.id, "document_id": document.id, "attempt": job.attempts}

    def run(self, storage: DocumentStorage, load_embedder: Callable[[], Embedder]) -> int:
        data = storage.get(self.storage_key)
        if data is None:
            raise UnprocessableDocumentError("file_missing")
        pages = extract_pages(data, self.mime_type, on_page=self.heartbeat)
        embedder = load_embedder()
        chunks = chunk_pages(
            pages,
            embedder.count_tokens,
            embedder.max_tokens,
            get_settings().max_chunks_per_document,
        )
        rows = []
        texts = texts_to_embed(chunks, embedder.count_tokens, embedder.max_tokens)
        vectors = embedder.embed(texts)
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
            self.heartbeat()
            rows.append(
                {
                    "organization_id": self.organization_id,
                    "document_id": self.document_id,
                    "chunk_index": index,
                    "page_number": chunk.page_number,
                    "content": chunk.content,
                    "embedding": vector,
                }
            )
        self._save(rows)
        return len(rows)

    def heartbeat(self) -> None:
        """Show that this worker is alive. Cheap to call often: it writes only now and then."""
        if time.monotonic() - self._renewed_at < HEARTBEAT_SECONDS:
            return
        with tenant_session(self.organization_id) as db:
            result = db.execute(
                update(IngestionJob)
                .where(
                    IngestionJob.id == self.job_id,
                    IngestionJob.status == JobStatus.RUNNING,
                    IngestionJob.attempts == self.attempt,
                )
                .values(due_at=_now() + LEASE)
            )
            db.commit()
        if result.rowcount == 0:
            raise JobLostError
        self._renewed_at = time.monotonic()

    def _lock(self, db: Session) -> tuple[Document, IngestionJob]:
        document, job = _lock_document_and_job(db, self.job_id)
        if (
            document is None
            or job is None
            or job.status != JobStatus.RUNNING
            or job.attempts != self.attempt
        ):
            raise JobLostError
        return document, job

    def _save(self, rows: list[dict]) -> None:
        """Replace the document's chunks and mark it ready: all of it, or nothing."""
        with tenant_session(self.organization_id) as db:
            document, job = self._lock(db)
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            db.execute(insert(DocumentChunk), rows)
            document.status = DocumentStatus.READY
            document.error_code = None
            document.index_version = index_version()
            job.status = JobStatus.SUCCEEDED
            job.error_code = None
            job.completed_at = _now()
            db.commit()

    def fail(self, code: str) -> None:
        """Give up: the user sees the reason and may retry by hand."""
        try:
            with tenant_session(self.organization_id) as db:
                _set_failed(*self._lock(db), code)
                db.commit()
        except JobLostError:
            logger.warning("job was deleted or taken over", extra=self.log)

    def retry_later_or_fail(self) -> None:
        if self.attempt >= MAX_ATTEMPTS:
            self.fail("processing_failed")
            return
        # 30 s, then 2 min: longer each time, so a struggling service can recover. The random
        # part stops many failed jobs from all coming back at the same moment.
        delay = 30 * 4 ** (self.attempt - 1) * random.uniform(1, 1.25)  # noqa: S311
        try:
            with tenant_session(self.organization_id) as db:
                _, job = self._lock(db)
                job.status = JobStatus.QUEUED
                job.error_code = "processing_failed"
                job.due_at = _now() + timedelta(seconds=delay)
                db.commit()
        except JobLostError:
            logger.warning("job was deleted or taken over", extra=self.log)


# --- Status ---------------------------------------------------------------------------------------


def latest_job(db: Session, document: Document) -> IngestionJob | None:
    return db.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.organization_id == document.organization_id,
            IngestionJob.document_id == document.id,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    )


def count_chunks(db: Session, document: Document) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(
                DocumentChunk.organization_id == document.organization_id,
                DocumentChunk.document_id == document.id,
            )
        )
        or 0
    )
