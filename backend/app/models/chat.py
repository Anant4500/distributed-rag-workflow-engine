import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class Conversation(Base):
    """A chat. Private to the person who started it, even from the organization's owner."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_conversations_organization_id"),
        Index("ix_conversations_user", "organization_id", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            ondelete="CASCADE",
            name="fk_messages_conversation",
        ),
        Index("ix_messages_conversation", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID]
    role: Mapped[MessageRole] = mapped_column(text_enum(MessageRole))
    content: Mapped[str] = mapped_column(Text)
    # [{"number": 1, "chunk_id": "...", "document_id": "...", "page_number": 2}, ...]
    # Only references: the cited text is looked up when shown, so deleting a document removes it.
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UsageOutcome(enum.StrEnum):
    ANSWERED = "answered"
    NO_EVIDENCE = "no_evidence"  # nothing relevant was found, so the model was not called
    UNSUPPORTED = "unsupported"  # the model found no answer in the sources
    ERROR = "error"


class CacheResult(enum.StrEnum):
    EXACT = "exact"  # reused: the same question
    SEMANTIC = "semantic"  # reused: a question with the same meaning
    MISS = "miss"  # nothing that could be reused
    ERROR = "error"  # Redis did not answer, so the question was answered as usual


class CheckResult(enum.StrEnum):
    """The second check: does a source say what the answer says?"""

    PASSED = "passed"
    REMOVED = "removed"  # at least one statement had no support and was left out
    FAILED = "failed"  # there was no verdict, so the answer is shown with a warning


class UsageLog(Base):
    """One question: which model, how many tokens, how long. Never the question or answer.

    If the first model was not available and the backup was asked, there are two rows with the same
    `request_id`. To count questions, leave out the rows that have `fallback_from`.

    The row of an answer has the same ID as the answer in `messages`. There is no foreign key,
    because either can exist without the other: failed questions have no message, and this row stays
    if the chat is deleted.
    """

    __tablename__ = "usage_logs"
    __table_args__ = (Index("ix_usage_logs_organization", "organization_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_id: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[UsageOutcome] = mapped_column(text_enum(UsageOutcome))
    error_code: Mapped[str | None] = mapped_column(String(50))
    provider: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(100))
    # NULL means "not reported by the provider", which is different from zero.
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    # What the calls would cost at the configured prices. On a free tier nothing is charged.
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    retrieval_ms: Mapped[int] = mapped_column(Integer)
    model_ms: Mapped[int | None] = mapped_column(Integer)
    # [{"chunk_id": "...", "similarity": 0.71, "vector_rank": 1, "keyword_rank": null}, ...]
    # for every chunk given to the model. A rank is null if that search did not find the chunk.
    retrieved: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # NULL if the answer cache was switched off.
    cache_result: Mapped[CacheResult | None] = mapped_column(text_enum(CacheResult))
    # How close the closest saved question was. NULL if none was compared by meaning.
    cache_similarity: Mapped[float | None] = mapped_column(Float)
    # Why this model was chosen: "command:compare", "rule:simple", ... NULL if there was no choice.
    route_reason: Mapped[str | None] = mapped_column(String(30))
    # Set on the row of the backup: the model that was asked first, but was not available.
    fallback_from: Mapped[str | None] = mapped_column(String(100))
    # The second check. NULL if there was none: switched off, no new answer, or test mode.
    check_result: Mapped[CheckResult | None] = mapped_column(text_enum(CheckResult))
    check_ms: Mapped[int | None] = mapped_column(Integer)
    check_prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    check_completion_tokens: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
