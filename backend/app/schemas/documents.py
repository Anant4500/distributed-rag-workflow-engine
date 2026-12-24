import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import DocumentStatus, JobStatus


class DocumentResponse(BaseModel):
    """`storage_key` is internal and deliberately not exposed."""

    id: uuid.UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: DocumentStatus
    error: str | None  # why processing failed, in words for the user
    is_outdated: bool  # made by an older version of the app; processing it again can help
    uploaded_by_name: str | None
    uploaded_by_email: str | None
    external_ai_allowed: bool
    can_manage: bool  # may delete or retry this document
    created_at: datetime


class ExternalAIUpdate(BaseModel):
    allowed: bool


class DocumentStatusResponse(BaseModel):
    """Details of the latest processing job."""

    status: DocumentStatus
    error: str | None
    chunk_count: int
    job_status: JobStatus | None
    attempts: int
    started_at: datetime | None
    completed_at: datetime | None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class DownloadResponse(BaseModel):
    url: str
    expires_in: int
