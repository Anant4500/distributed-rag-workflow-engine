import enum
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum

EMBEDDING_DIMENSIONS = 384


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def _document_fk(name: str) -> ForeignKeyConstraint:
    # Both columns together: a row can never claim one tenant but point at another's document.
    return ForeignKeyConstraint(
        ["organization_id", "document_id"],
        ["documents.organization_id", "documents.id"],
        ondelete="CASCADE",
        name=name,
    )


class IngestionJob(Base):
    """One request to process a document. The database, not Redis, is the source of truth."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        _document_fk("fk_ingestion_jobs_document"),
        Index(
            "uq_ingestion_jobs_active",
            "document_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index(
            "ix_ingestion_jobs_due",
            "due_at",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_ingestion_jobs_document", "organization_id", "document_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    status: Mapped[JobStatus] = mapped_column(
        text_enum(JobStatus), default=JobStatus.QUEUED, server_default="queued"
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # If the job is still unfinished at this time, the sweep sends it to a worker (again):
    #   queued  -> the message was lost, or a retry's waiting time is over
    #   running -> the worker stopped renewing this time, so it has died
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentChunk(Base):
    """A searchable piece of a document: its text, its page and its embedding vector."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        _document_fk("fk_document_chunks_document"),
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_index"),
        Index("ix_document_chunks_document", "organization_id", "document_id"),
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    chunk_index: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)  # None for plain text files
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    # The words of `content` for keyword search: stemmed, without "the", "and" and so on.
    # PostgreSQL writes this column itself, so it can never be missing or out of date.
    content_tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, content)", persisted=True)
    )
