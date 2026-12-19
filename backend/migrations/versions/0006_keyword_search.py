"""Keyword search: the words of every chunk, kept up to date by PostgreSQL.

Revision ID: 0006_keyword_search
Revises: 0005_chat
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0006_keyword_search"
down_revision: str | None = "0005_chat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A generated column: PostgreSQL fills it for all existing chunks now, and for every new one.
    # This rewrites the table and locks it meanwhile, so a large one needs a maintenance window.
    #
    # There is deliberately no GIN index. With row-level security PostgreSQL has to check the
    # tenant before it may run the text match, so the app could never use one. See ADR 0009.
    op.add_column(
        "document_chunks",
        sa.Column(
            "content_tsv",
            TSVECTOR(),
            sa.Computed("to_tsvector('english'::regconfig, content)", persisted=True),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("document_chunks", "content_tsv")
