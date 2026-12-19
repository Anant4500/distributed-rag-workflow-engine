"""Documents of one organization. Every route needs an active membership (`MemberContext`)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status

from app.schemas.documents import DocumentListResponse, DocumentResponse, DownloadResponse
from app.security.dependencies import AppSettings, DbSession, MemberContext, OrgContext
from app.services import documents as service
from app.services.storage import DocumentStorage, get_storage

router = APIRouter(prefix="/organizations/{organization_id}/documents", tags=["documents"])
Storage = Annotated[DocumentStorage, Depends(get_storage)]


def _document(context: OrgContext, row: service.DocumentRow) -> DocumentResponse:
    document, uploader_email = row
    return DocumentResponse(
        id=document.id,
        filename=document.filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        status=document.status,
        uploaded_by_email=uploader_email,
        can_delete=service.can_delete(context, document),
        created_at=document.created_at,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile,
    context: MemberContext,
    db: DbSession,
    storage: Storage,
    settings: AppSettings,
) -> DocumentResponse:
    """Upload one PDF or TXT file."""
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
) -> DocumentListResponse:
    """Newest first."""
    rows, total = service.list_documents(db, context, limit, offset)
    return DocumentListResponse(items=[_document(context, row) for row in rows], total=total)


@router.get("/{document_id}")
def read_document(document_id: UUID, context: MemberContext, db: DbSession) -> DocumentResponse:
    return _document(context, service.get_document(db, context, document_id))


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
    document_id: UUID, context: MemberContext, db: DbSession, storage: Storage
) -> None:
    """Delete a document permanently: admins and owners, or the member who uploaded it."""
    service.delete_document(db, storage, context, document_id)
