"""Finds the document chunks closest in meaning to a question, within one organization."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentChunk, DocumentStatus
from app.security.dependencies import OrgContext


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: UUID
    document_id: UUID
    page_number: int | None
    content: str
    external_ai_allowed: bool
    similarity: float  # 1 = same direction (same meaning), 0 = unrelated


def _searchable(context: OrgContext, *, for_external_ai: bool) -> ColumnElement[bool]:
    """Which documents may be used. THE place where consent is applied."""
    conditions = [
        Document.organization_id == context.organization_id,
        Document.status == DocumentStatus.READY,
        # Vectors made by another embedding model cannot be compared with the question's.
        Document.index_version.startswith(f"{get_settings().embedding_model}|", autoescape=True),
    ]
    if for_external_ai:
        conditions.append(Document.external_ai_allowed.is_(True))
    return and_(*conditions)


def search(
    db: Session, context: OrgContext, vector: list[float], *, for_external_ai: bool
) -> list[RetrievedChunk]:
    """Return the best matches, best first, leaving out those that are clearly unrelated."""
    settings = get_settings()
    # Compare with every permitted chunk instead of using the vector index. That index covers all
    # tenants and is approximate: next to a large organization, a small one's chunks can be
    # missed completely. The "+ 0" keeps PostgreSQL from choosing it. Measurements: ADR 0008.
    distance = DocumentChunk.embedding.cosine_distance(vector) + 0
    rows = db.execute(
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.page_number,
            DocumentChunk.content,
            Document.external_ai_allowed,
            distance.label("distance"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == context.organization_id,
            _searchable(context, for_external_ai=for_external_ai),
        )
        .order_by(distance)
        .limit(settings.retrieval_top_k)
    )
    chunks = [RetrievedChunk(*row[:5], similarity=1 - row.distance) for row in rows]
    return [c for c in chunks if c.similarity >= settings.retrieval_min_similarity]


def count_documents(db: Session, context: OrgContext, *, for_external_ai: bool) -> tuple[int, int]:
    """Processed documents that a question would search, and those it would leave out."""
    total, searchable = db.execute(
        select(
            func.count(),
            func.count().filter(_searchable(context, for_external_ai=for_external_ai)),
        ).where(
            Document.organization_id == context.organization_id,
            Document.status == DocumentStatus.READY,
        )
    ).one()
    return searchable, total - searchable
