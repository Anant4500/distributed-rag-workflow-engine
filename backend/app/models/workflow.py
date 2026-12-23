import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum
from app.models.ingestion import JobStatus


class WorkflowType(enum.StrEnum):
    SUMMARIZE = "summarize"
    COMPARE = "compare"
    REPORT = "report"


class ToolName(enum.StrEnum):
    """Everything a workflow can do. There is no tool for code, SQL, files or the internet."""

    SEARCH_DOCUMENTS = "search_documents"
    SUMMARIZE_DOCUMENT = "summarize_document"
    COMPARE_DOCUMENTS = "compare_documents"
    CREATE_REPORT = "create_report"


class StepAction(enum.StrEnum):
    READ = "read"  # take a document's passages from the database
    PLAN = "plan"  # a model suggests what to search for
    SEARCH = "search"
    TAKE_NOTES = "take_notes"  # a model reads one part of a long document
    WRITE = "write"  # a model writes the result


class WorkflowRun(Base):
    """One started workflow. Private to the person who started it, like a chat."""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_workflow_runs_organization_id"),
        Index("ix_workflow_runs_user", "organization_id", "initiated_by", "created_at"),
        Index(
            "uq_workflow_runs_active",
            "organization_id",
            "initiated_by",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index(
            "ix_workflow_runs_due",
            "due_at",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    workflow_type: Mapped[WorkflowType] = mapped_column(text_enum(WorkflowType))
    status: Mapped[JobStatus] = mapped_column(
        text_enum(JobStatus), default=JobStatus.QUEUED, server_default="queued"
    )
    # Who gets the texts, as the person was told when they started it. A worker that is set up for
    # another provider refuses the run.
    provider: Mapped[str] = mapped_column(String(50))
    # The checked arguments of the workflow: IDs of documents, and the topic if there is one.
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Only for reports: what was searched for. Here and not in the steps, because it is private.
    searches: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    # The result: sections, citations and notes (see app/workflows/results.py).
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    # If the run is still unfinished at this time, the sweep looks at it:
    #   queued  -> the message was lost, so it is sent again
    #   running -> the worker has died, so the run is marked as failed. It is never repeated by
    #              itself, because that could use up AI requests again and again.
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowStep(Base):
    """The log of the workflows: which tool did what, for whom, how long, and with which result.

    Contains no text, neither from documents nor from people, because `usage_logs` contains none
    either and owners and admins see both added up on the dashboard. A row stays if the run is
    deleted: the AI requests were made.
    """

    __tablename__ = "workflow_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["workflow_runs.organization_id", "workflow_runs.id"],
            ondelete="SET NULL (run_id)",
            name="fk_workflow_steps_run",
        ),
        UniqueConstraint("run_id", "position", name="uq_workflow_steps_run_position"),
        Index("ix_workflow_steps_organization", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    run_id: Mapped[uuid.UUID | None]
    position: Mapped[int] = mapped_column(Integer)  # 1, 2, 3, ...
    tool: Mapped[ToolName] = mapped_column(text_enum(ToolName))
    action: Mapped[StepAction] = mapped_column(text_enum(StepAction))
    status: Mapped[JobStatus] = mapped_column(text_enum(JobStatus), default=JobStatus.RUNNING)
    # Numbers and IDs only, such as {"document_id": "...", "passages": 22}.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(50))
    # NULL if no model was asked. Written just before the request, so a crash cannot hide it.
    provider: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(100))
    # NULL means "not reported by the provider", which is different from zero.
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
