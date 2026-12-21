"""Usage log: whether an answer was reused, and why a model was chosen.

Revision ID: 0007_answer_cache
Revises: 0006_keyword_search
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_answer_cache"
down_revision: str | None = "0006_keyword_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # All four may be empty, so existing rows stay as they are. Saved answers are not in PostgreSQL.
    op.add_column("usage_logs", sa.Column("cache_result", sa.String(20)))
    op.add_column("usage_logs", sa.Column("cache_similarity", sa.Float()))
    op.add_column("usage_logs", sa.Column("route_reason", sa.String(30)))
    op.add_column("usage_logs", sa.Column("fallback_from", sa.String(100)))
    op.create_check_constraint(
        op.f("ck_usage_logs_cache_result"),
        "usage_logs",
        "cache_result IN ('exact', 'semantic', 'miss', 'error')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_usage_logs_cache_result"), "usage_logs", type_="check")
    for column in ("fallback_from", "route_reason", "cache_similarity", "cache_result"):
        op.drop_column("usage_logs", column)
