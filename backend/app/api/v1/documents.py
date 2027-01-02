"""Documents of one organization. Every route needs an active membership (`MemberContext`)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status

from app.schemas.documents import (
    DocumentListResponse,
    DocumentResponse,
    DocumentStatusResponse,
    DownloadResponse,
    ExternalAIUpdate,
)
from app.schemas.names import Storable
from app.security.dependencies import (
    AdminContext,
    AppSettings,
    DbSession,
    EditorContext,
    MemberContext,
    OrgContext,
    RequestLimits,
)
from app.services import documents as service
from app.services.ingestion import ERROR_MESSAGES
from app.services.storage import DocumentStorage, get_storage

router = APIRouter(prefix="/organizations/{organization_id}/documents", tags=["documents"])
Storage = Annotated[DocumentStorage, Depends(get_storage)]


def _error(code: str | None) -> str | None:
    return ERROR_MESSAGES.get(code, ERROR_MESSAGES["processing_failed"]) if code else None


def _document(context: OrgContext, row: service.DocumentRow) -> DocumentResponse:
    document, uploader_name, uploader_email = row
    return DocumentResponse(
        id=document.id,
        filename=document.filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        status=document.status,
        error=_error(document.error_code),
        is_outdated=service.is_outdated(document),
        uploaded_by_name=uploader_name,
        uploaded_by_email=uploader_email,
        external_ai_allowed=document.external_ai_allowed,
        can_manage=service.can_manage(context),
        created_at=document.created_at,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile,
    context: EditorContext,
    db: DbSession,
    storage: Storage,
    settings: AppSettings,
    limits: RequestLimits,
) -> DocumentResponse:
    """Upload one PDF or TXT file: editors, admins and owners. It is processed in the background,
    see its `status`."""
    limits.processing(context.user_id)
    row = service.upload_document(
        db,
        storage,
        context,
        stream=file.file,
        filename=file.filename or "",
        content_type=file.content_type or "",
        max_bytes=settings.max_upload_bytes,
    )
    return _document(context, row)


@router.get("")
def list_documents(
    context: MemberContext,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    search: Annotated[str, Query(max_length=255), Storable] = "",
) -> DocumentListResponse:
    """Newest first. `search` finds a part of the file name."""
    rows, total = service.list_documents(db, context, limit, offset, search.strip())
    return DocumentListResponse(items=[_document(context, row) for row in rows], total=total)


@router.get("/{document_id}")
def read_document(document_id: UUID, context: MemberContext, db: DbSession) -> DocumentResponse:
    return _document(context, service.get_document(db, context, document_id))


@router.get("/{document_id}/status")
def read_status(document_id: UUID, context: MemberContext, db: DbSession) -> DocumentStatusResponse:
    document, job, chunk_count = service.get_status(db, context, document_id)
    return DocumentStatusResponse(
        status=document.status,
        error=_error(document.error_code),
        chunk_count=chunk_count,
        job_status=job.status if job else None,
        attempts=job.attempts if job else 0,
        started_at=job.started_at if job else None,
        completed_at=job.completed_at if job else None,
    )


@router.post("/{document_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_document(
    document_id: UUID, context: EditorContext, db: DbSession, limits: RequestLimits
) -> DocumentResponse:
    """Process a failed or outdated document again: editors, admins and owners."""
    limits.processing(context.user_id)
    return _document(context, service.retry_document(db, context, document_id))


@router.put("/{document_id}/external-ai")
def set_external_ai(
    document_id: UUID, body: ExternalAIUpdate, context: AdminContext, db: DbSession
) -> DocumentResponse:
    """Allow or forbid using this document with an external AI provider. Owners and admins only."""
    return _document(context, service.set_external_ai(db, context, document_id, body.allowed))


@router.post("/{document_id}/download")
def create_download(
    document_id: UUID,
    response: Response,
    context: MemberContext,
    db: DbSession,
    storage: Storage,
    settings: AppSettings,
) -> DownloadResponse:
    """Create a signed link to the file. POST, because every link is logged and is temporary."""
    url = service.create_download_url(db, storage, context, document_id)
    response.headers["Cache-Control"] = "no-store"
    return DownloadResponse(url=url, expires_in=settings.download_url_seconds)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: UUID, context: EditorContext, db: DbSession, storage: Storage
) -> None:
    """Delete a document permanently: editors, admins and owners."""
    service.delete_document(db, storage, context, document_id)
