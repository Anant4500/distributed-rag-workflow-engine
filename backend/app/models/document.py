import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum


class DocumentStatus(enum.StrEnum):
    UPLOADED = "uploaded"  # stored, waiting for a worker
    PROCESSING = "processing"
    READY = "ready"  # every chunk is stored and searchable
    FAILED = "failed"


class Document(Base):
    """Metadata of an uploaded file. The file itself is in object storage under `storage_key`."""

    __tablename__ = "documents"
    __table_args__ = (
        # The same file twice in one organization would only add cost and duplicate answers.
        # Per organization: a global rule would reveal that another tenant has the file.
        UniqueConstraint("organization_id", "checksum", name="uq_documents_organization_checksum"),
        # Lets other tables reference (organization, document) as a pair; see models/ingestion.py.
        UniqueConstraint("organization_id", "id", name="uq_documents_organization_id"),
        Index("ix_documents_organization_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64))  # SHA-256 of the content
    status: Mapped[DocumentStatus] = mapped_column(
        text_enum(DocumentStatus), default=DocumentStatus.UPLOADED, server_default="uploaded"
    )
    error_code: Mapped[str | None] = mapped_column(String(50))  # why processing failed
    # Embedding model and chunker that produced the chunks, to find outdated documents later.
    index_version: Mapped[str | None] = mapped_column(String(100))
    # Consent by an owner or admin to send this document's text to an external AI provider.
    external_ai_allowed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
