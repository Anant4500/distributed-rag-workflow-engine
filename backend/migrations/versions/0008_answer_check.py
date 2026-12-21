"""Usage log: the second check of an answer, with its time and tokens.

Revision ID: 0008_answer_check
Revises: 0007_answer_cache
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_answer_check"
down_revision: str | None = "0007_answer_cache"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # All four may be empty, so existing rows stay as they are.
    op.add_column("usage_logs", sa.Column("check_result", sa.String(20)))
    op.add_column("usage_logs", sa.Column("check_ms", sa.Integer()))
    op.add_column("usage_logs", sa.Column("check_prompt_tokens", sa.Integer()))
    op.add_column("usage_logs", sa.Column("check_completion_tokens", sa.Integer()))
    op.create_check_constraint(
        op.f("ck_usage_logs_check_result"),
        "usage_logs",
        "check_result IN ('passed', 'removed', 'failed')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_usage_logs_check_result"), "usage_logs", type_="check")
    for column in ("check_completion_tokens", "check_prompt_tokens", "check_ms", "check_result"):
        op.drop_column("usage_logs", column)
