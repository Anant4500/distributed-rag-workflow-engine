"""Ingestion jobs, document chunks with embeddings, and the job sweep function.

Revision ID: 0004_ingestion
Revises: 0003_documents
Create Date: 2026-12-19
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

from app.core.config import get_settings

revision: str = "0004_ingestion"
down_revision: str | None = "0003_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE = sa.text("status IN ('queued', 'running')")


def _document_fk(name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["organization_id", "document_id"],
        ["documents.organization_id", "documents.id"],
        ondelete="CASCADE",
        name=name,
    )


def upgrade() -> None:
    op.add_column("documents", sa.Column("error_code", sa.String(50)))
    op.add_column("documents", sa.Column("index_version", sa.String(100)))
    op.create_unique_constraint(
        "uq_documents_organization_id", "documents", ["organization_id", "id"]
    )

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_code", sa.String(50)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _document_fk("fk_ingestion_jobs_document"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name=op.f("ck_ingestion_jobs_status"),
        ),
    )
    # At most one unfinished job per document, even if "retry" is clicked twice at once.
    op.create_index(
        "uq_ingestion_jobs_active",
        "ingestion_jobs",
        ["document_id"],
        unique=True,
        postgresql_where=_ACTIVE,
    )
    op.create_index("ix_ingestion_jobs_due", "ingestion_jobs", ["due_at"], postgresql_where=_ACTIVE)
    op.create_index(
        "ix_ingestion_jobs_document",
        "ingestion_jobs",
        ["organization_id", "document_id", "created_at"],
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer()),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        _document_fk("fk_document_chunks_document"),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_index"),
    )
    op.create_index(
        "ix_document_chunks_document", "document_chunks", ["organization_id", "document_id"]
    )
    op.create_index(
        "ix_document_chunks_embedding",
        "document_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    for table in ("ingestion_jobs", "document_chunks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} "
            "USING (organization_id = app_current_org_id()) "
            "WITH CHECK (organization_id = app_current_org_id())"
        )

    # The sweep must find overdue jobs of ALL tenants, which RLS forbids to the worker's role.
    # Instead of giving that role more access, this function runs with its owner's rights
    # (SECURITY DEFINER) and does exactly one thing: requeue overdue jobs and return their IDs.
    # The fixed search_path stops a caller from substituting their own tables.
    op.execute(
        """
        CREATE FUNCTION app_requeue_overdue_jobs(max_jobs integer)
        RETURNS TABLE (job_id uuid, organization_id uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            UPDATE public.ingestion_jobs AS job
            SET status = 'queued', due_at = now() + interval '5 minutes'
            WHERE job.id IN (
                SELECT overdue.id FROM public.ingestion_jobs AS overdue
                WHERE overdue.status IN ('queued', 'running') AND overdue.due_at <= now()
                ORDER BY overdue.due_at
                LIMIT least(max_jobs, 1000)
                FOR UPDATE SKIP LOCKED
            )
            RETURNING job.id, job.organization_id
        $$
        """
    )
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    op.execute("REVOKE ALL ON FUNCTION app_requeue_overdue_jobs(integer) FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION app_requeue_overdue_jobs(integer) TO "{role}"')

    # Documents uploaded before this version have no job yet; the first sweep picks these up.
    op.execute(
        "INSERT INTO ingestion_jobs (id, organization_id, document_id, due_at) "
        "SELECT gen_random_uuid(), organization_id, id, now() FROM documents "
        "WHERE status = 'uploaded'"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION app_requeue_overdue_jobs(integer)")
    op.drop_table("document_chunks")
    op.drop_table("ingestion_jobs")
    # Without chunks nothing is "ready" any more; a later upgrade processes these again.
    op.execute("UPDATE documents SET status = 'uploaded'")
    op.drop_constraint("uq_documents_organization_id", "documents", type_="unique")
    op.drop_column("documents", "index_version")
    op.drop_column("documents", "error_code")
