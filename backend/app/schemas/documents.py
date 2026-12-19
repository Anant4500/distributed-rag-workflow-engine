import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import DocumentStatus


class DocumentResponse(BaseModel):
    """`storage_key` is internal and deliberately not exposed."""

    id: uuid.UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: DocumentStatus
    uploaded_by_email: str | None
    can_delete: bool
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class DownloadResponse(BaseModel):
    url: str
    expires_in: int
