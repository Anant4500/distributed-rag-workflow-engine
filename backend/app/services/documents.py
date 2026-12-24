"""Upload, list, download and delete an organization's documents.

A document lives in two places, a database row and a stored file, and no transaction covers both.
The order of steps therefore decides what a crash can leave behind:

- Upload: reserve the row and its processing job, store the file, commit, then notify a worker.
  A failure leaves at worst an unlisted file, never a listed document without a file.
- Delete: remove the file, then commit the row's removal. A failure leaves at worst a listed
  document that can be deleted again, never a "deleted" document whose content is still stored.
"""

import logging
import uuid
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models import Document, DocumentStatus, IngestionJob, Role, User
from app.security.dependencies import OrgContext
from app.services import ingestion
from app.services.answer_cache import get_answer_cache
from app.services.budgets import check_space_for
from app.services.file_validation import validate_upload
from app.services.organizations import record_audit
from app.services.storage import DocumentStorage

logger = logging.getLogger(__name__)

# A document, and the name and email of the person who uploaded it.
DocumentRow = tuple[Document, str | None, str | None]


def _select_documents(context: OrgContext):
    # Explicit filter in addition to RLS: two independent layers (ADR 0005).
    return (
        select(Document, User.name, User.email)
        .outerjoin(User, User.id == Document.uploaded_by)
        .where(Document.organization_id == context.organization_id)
    )


def upload_document(
    db: Session,
    storage: DocumentStorage,
    context: OrgContext,
    *,
    stream: BinaryIO,
    filename: str,
    content_type: str,
    max_bytes: int,
) -> DocumentRow:
    _assert_can_manage(context)
    file = validate_upload(stream, filename, content_type, max_bytes)
    check_space_for(db, context, file.size_bytes)
    document_id = uuid.uuid4()
    document = Document(
        id=document_id,
        organization_id=context.organization_id,
        uploaded_by=context.user_id,
        # Built from our own IDs only, so a filename can never influence where a file goes.
        storage_key=f"organizations/{context.organization_id}/documents/{document_id}",
        filename=file.filename,
        mime_type=file.mime_type,
        size_bytes=file.size_bytes,
        checksum=file.checksum,
    )
    db.add(document)
    record_audit(db, context, "document.uploaded", "document", document_id)
    try:
        db.flush()  # the UNIQUE constraint also catches two identical uploads at once
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(Document.filename).where(
                Document.organization_id == context.organization_id,
                Document.checksum == file.checksum,
            )
        )
        raise ConflictError(
            "duplicate_document", f'This file was already uploaded as "{existing}".'
        ) from exc

    job = ingestion.create_job(db, document)
    try:
        storage.put(document.storage_key, stream, file.mime_type)
        db.commit()
    except Exception:
        db.rollback()
        _discard(storage, document.storage_key)
        raise
    logger.info(
        "document uploaded",
        extra={"document_id": document_id, "size_bytes": file.size_bytes, "mime": file.mime_type},
    )
    ingestion.send_job(context.organization_id, job.id)
    return get_document(db, context, document_id)


def _discard(storage: DocumentStorage, key: str) -> None:
    """Best effort clean-up after a failed upload; the original error matters more."""
    try:
        storage.delete(key)
    except AppError:
        logger.error("orphaned file left in storage", extra={"storage_key": key})


def list_documents(
    db: Session, context: OrgContext, limit: int, offset: int, search: str = ""
) -> tuple[list[DocumentRow], int]:
    """Newest first. `search` is a part of the file name, in capital or small letters."""
    found = _select_documents(context)
    if search:
        # `autoescape`: "%" and "_" are ordinary characters of a name here, and not wildcards.
        found = found.where(Document.filename.icontains(search, autoescape=True))
    total = db.scalar(select(func.count()).select_from(found.subquery()))
    rows = db.execute(
        found.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    )
    return [(document, name, email) for document, name, email in rows], total or 0


def get_document(db: Session, context: OrgContext, document_id: uuid.UUID) -> DocumentRow:
    row = db.execute(_select_documents(context).where(Document.id == document_id)).one_or_none()
    if row is None:
        raise NotFoundError("document_not_found", "Document not found.")
    return row[0], row[1], row[2]


def create_download_url(
    db: Session, storage: DocumentStorage, context: OrgContext, document_id: uuid.UUID
) -> str:
    """Return a short-lived link. Anyone holding it can download the file until it expires."""
    document, *_ = get_document(db, context, document_id)
    url = storage.signed_download_url(document.storage_key, document.filename, document.mime_type)
    record_audit(db, context, "document.download", "document", document_id)
    db.commit()
    return url


def can_manage(context: OrgContext) -> bool:
    """Editors, admins and owners add, process and delete documents. All answers are based on them,
    so members only use them, also those that they have added in another role."""
    return context.role.rank >= Role.EDITOR.rank


def _assert_can_manage(context: OrgContext) -> None:
    """The routes check this as well."""
    if not can_manage(context):
        raise ForbiddenError(
            "insufficient_role", "Only editors, admins and owners can manage documents."
        )


def is_outdated(document: Document) -> bool:
    """Whether its passages come from an older chunker or from another embedding model."""
    return (
        document.status == DocumentStatus.READY
        and document.index_version != ingestion.index_version()
    )


def _lock_managed_document(db: Session, context: OrgContext, document_id: uuid.UUID) -> Document:
    document = db.scalar(
        select(Document)
        .where(Document.organization_id == context.organization_id, Document.id == document_id)
        .with_for_update()
    )
    if document is None:
        raise NotFoundError("document_not_found", "Document not found.")
    _assert_can_manage(context)
    return document


def get_status(
    db: Session, context: OrgContext, document_id: uuid.UUID
) -> tuple[Document, IngestionJob | None, int]:
    document, *_ = get_document(db, context, document_id)
    return document, ingestion.latest_job(db, document), ingestion.count_chunks(db, document)


def retry_document(db: Session, context: OrgContext, document_id: uuid.UUID) -> DocumentRow:
    """Process a document again, with a new job and fresh attempts.

    Possible if it failed or is outdated. Its passages are replaced, so older answers that cite
    them can no longer show them.
    """
    document = _lock_managed_document(db, context, document_id)
    if document.status != DocumentStatus.FAILED and not is_outdated(document):
        raise ConflictError("not_failed", "Only failed or outdated documents can be retried.")
    document.status = DocumentStatus.UPLOADED
    document.error_code = None
    job = ingestion.create_job(db, document)
    record_audit(db, context, "document.retried", "document", document_id)
    db.commit()
    ingestion.send_job(context.organization_id, job.id)
    return get_document(db, context, document_id)


def set_external_ai(
    db: Session, context: OrgContext, document_id: uuid.UUID, allowed: bool
) -> DocumentRow:
    """Allow or forbid sending a document's text to an external AI provider.

    Owners and admins only, even for an editor's own upload. The route checks this as well.
    """
    if context.role.rank < Role.ADMIN.rank:
        raise ForbiddenError("insufficient_role", "Only owners and admins can change this.")
    document = _lock_managed_document(db, context, document_id)
    if document.external_ai_allowed != allowed:
        document.external_ai_allowed = allowed
        action = "document.external_ai_allowed" if allowed else "document.external_ai_forbidden"
        record_audit(db, context, action, "document", document_id)
    db.commit()
    if not allowed:
        get_answer_cache().clear(context.organization_id)
    return get_document(db, context, document_id)


def delete_document(
    db: Session, storage: DocumentStorage, context: OrgContext, document_id: uuid.UUID
) -> None:
    """Delete the file and the row; its jobs and chunks go with it (ON DELETE CASCADE)."""
    document = _lock_managed_document(db, context, document_id)
    key = document.storage_key
    db.delete(document)
    record_audit(db, context, "document.deleted", "document", document_id)
    db.flush()  # surface database errors before the irreversible step
    storage.delete(key)
    db.commit()
    get_answer_cache().clear(context.organization_id)
    logger.info("document deleted", extra={"document_id": document_id})
