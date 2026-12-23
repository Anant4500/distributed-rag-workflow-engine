"""Workflows: the runs, the log of their steps, and the function that finds abandoned runs.

Revision ID: 0009_workflows
Revises: 0008_answer_check
Create Date: 2026-12-23
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.config import get_settings

revision: str = "0009_workflows"
down_revision: str | None = "0008_answer_check"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE = sa.text("status IN ('queued', 'running')")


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
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        sa.Column(
            "initiated_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workflow_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("input", JSONB(), nullable=False),
        sa.Column("searches", JSONB()),
        sa.Column("output", JSONB()),
        sa.Column("error_code", sa.String(50)),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        _created_at(),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("organization_id", "id", name="uq_workflow_runs_organization_id"),
        sa.CheckConstraint(
            "workflow_type IN ('summarize', 'compare', 'report')",
            name=op.f("ck_workflow_runs_type"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_workflow_runs_status"),
        ),
    )
    op.create_index(
        "ix_workflow_runs_user", "workflow_runs", ["organization_id", "initiated_by", "created_at"]
    )
    # At most one unfinished run per person, even if "Start" is clicked twice at once.
    op.create_index(
        "uq_workflow_runs_active",
        "workflow_runs",
        ["organization_id", "initiated_by"],
        unique=True,
        postgresql_where=_ACTIVE,
    )
    op.create_index("ix_workflow_runs_due", "workflow_runs", ["due_at"], postgresql_where=_ACTIVE)

    op.create_table(
        "workflow_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(20), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("error_code", sa.String(50)),
        sa.Column("provider", sa.String(50)),
        sa.Column("model", sa.String(100)),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 8)),
        sa.Column("duration_ms", sa.Integer()),
        _created_at(),
        # Both columns together: a step can never claim one tenant but belong to another's run.
        # Only `run_id` becomes NULL when a run is deleted; the step stays with its organization.
        sa.ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["workflow_runs.organization_id", "workflow_runs.id"],
            ondelete="SET NULL (run_id)",
            name="fk_workflow_steps_run",
        ),
        sa.UniqueConstraint("run_id", "position", name="uq_workflow_steps_run_position"),
        sa.CheckConstraint(
            "tool IN ('search_documents', 'summarize_document', 'compare_documents', "
            "'create_report')",
            name=op.f("ck_workflow_steps_tool"),
        ),
        sa.CheckConstraint(
            "action IN ('read', 'plan', 'search', 'take_notes', 'write')",
            name=op.f("ck_workflow_steps_action"),
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name=op.f("ck_workflow_steps_status")
        ),
    )
    op.create_index(
        "ix_workflow_steps_organization", "workflow_steps", ["organization_id", "created_at"]
    )

    policies = {
        # Private, like a chat: the result can quote documents, and the topic is the user's own.
        "workflow_runs": (
            "organization_id = app_current_org_id() AND initiated_by = app_current_user_id()"
        ),
        # Without any text, like usage_logs. The dashboard adds them up for owners and admins.
        "workflow_steps": "organization_id = app_current_org_id()",
    }
    for table, rule in policies.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING ({rule}) WITH CHECK ({rule})")

    # As in 0004: the sweep must find overdue runs of ALL tenants and people, which RLS forbids to
    # the worker's role. This function does exactly one thing and returns only IDs.
    #   queued  -> send it again. After an hour, give up: nobody expects it to start any more.
    #   running -> the worker has died. Never repeat it, because AI requests may have been made.
    op.execute(
        """
        CREATE FUNCTION app_sweep_workflow_runs(max_runs integer)
        RETURNS TABLE (run_id uuid, organization_id uuid, user_id uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            WITH overdue AS (
                SELECT run.id, run.status, run.created_at < now() - interval '1 hour' AS too_late
                FROM public.workflow_runs AS run
                WHERE run.status IN ('queued', 'running') AND run.due_at <= now()
                ORDER BY run.due_at
                LIMIT least(max_runs, 1000)
                FOR UPDATE SKIP LOCKED
            ), ended AS (
                UPDATE public.workflow_runs AS run
                SET status = 'failed', completed_at = now(), error_code =
                    CASE overdue.status WHEN 'running' THEN 'interrupted' ELSE 'not_started' END
                FROM overdue
                WHERE run.id = overdue.id AND (overdue.status = 'running' OR overdue.too_late)
                RETURNING run.id
            ), ended_steps AS (
                UPDATE public.workflow_steps AS step
                SET status = 'failed', error_code = 'interrupted'
                WHERE step.status = 'running' AND step.run_id IN (SELECT ended.id FROM ended)
            )
            UPDATE public.workflow_runs AS run
            SET due_at = now() + interval '5 minutes'
            FROM overdue
            WHERE run.id = overdue.id AND overdue.status = 'queued' AND NOT overdue.too_late
            RETURNING run.id, run.organization_id, run.initiated_by
        $$
        """
    )
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    op.execute("REVOKE ALL ON FUNCTION app_sweep_workflow_runs(integer) FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION app_sweep_workflow_runs(integer) TO "{role}"')


def downgrade() -> None:
    op.execute("DROP FUNCTION app_sweep_workflow_runs(integer)")
    op.drop_table("workflow_steps")
    op.drop_table("workflow_runs")
