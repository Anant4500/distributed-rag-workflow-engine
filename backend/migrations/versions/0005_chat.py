"""Chat, usage logs, and consent to send a document to an external AI provider.

Revision ID: 0005_chat
Revises: 0004_ingestion
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0005_chat"
down_revision: str | None = "0004_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _organization_id() -> sa.Column:
    return sa.Column(
        "organization_id",
        sa.Uuid(),
        sa.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    # False for every existing document too: consent must be given, never assumed.
    op.add_column(
        "documents",
        sa.Column("external_ai_allowed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("title", sa.String(100), nullable=False),
        _created_at(),
        sa.UniqueConstraint("organization_id", "id", name="uq_conversations_organization_id"),
    )
    op.create_index(
        "ix_conversations_user", "conversations", ["organization_id", "user_id", "created_at"]
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            ondelete="CASCADE",
            name="fk_messages_conversation",
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_messages_role")),
    )
    op.create_index("ix_messages_conversation", "messages", ["conversation_id", "created_at"])
    op.create_table(
        "usage_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("request_id", sa.String(100)),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("error_code", sa.String(50)),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 8)),
        sa.Column("retrieval_ms", sa.Integer(), nullable=False),
        sa.Column("model_ms", sa.Integer()),
        sa.Column("retrieved", JSONB(), nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "outcome IN ('answered', 'no_evidence', 'unsupported', 'error')",
            name=op.f("ck_usage_logs_outcome"),
        ),
    )
    op.create_index("ix_usage_logs_organization", "usage_logs", ["organization_id", "created_at"])

    policies = {
        "conversations": (
            "organization_id = app_current_org_id() AND user_id = app_current_user_id()"
        ),
        # The inner query obeys the policy above, so only the user's own chats match.
        "messages": (
            "organization_id = app_current_org_id() "
            "AND conversation_id IN (SELECT id FROM conversations)"
        ),
        "usage_logs": "organization_id = app_current_org_id()",
    }
    for table, rule in policies.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING ({rule}) WITH CHECK ({rule})")


def downgrade() -> None:
    op.drop_table("usage_logs")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_column("documents", "external_ai_allowed")
