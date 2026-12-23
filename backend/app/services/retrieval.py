"""Finds the document chunks that fit a question, within one organization.

Two searches are available, one by meaning (vectors) and one by words. See ADR 0008 and 0009.
"""

import hashlib
from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy import ColumnElement, Select, Text, and_, cast, func, select
from sqlalchemy.dialects.postgresql import ARRAY, TSQUERY, phraseto_tsquery
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentChunk, DocumentStatus
from app.security.dependencies import OrgContext
from app.services.text_processing import find_title


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: UUID
    document_id: UUID
    page_number: int | None
    content: str
    external_ai_allowed: bool
    similarity: float  # 1 = same direction (same meaning), 0 = unrelated
    # Position in each search's own list, starting at 1. None if that search did not find it.
    vector_rank: int | None = None
    keyword_rank: int | None = None


def _searchable(context: OrgContext, *, for_external_ai: bool) -> ColumnElement[bool]:
    """Which documents a search may use, including the first check of consent."""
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
    db: Session, context: OrgContext, question: str, vector: list[float], *, for_external_ai: bool
) -> list[RetrievedChunk]:
    """Return the best matches, best first, leaving out those that are clearly unrelated.

    `vector` is the embedding of `question`. RETRIEVAL_MODE decides which searches are used. Each of
    them reads only what this organization may use; nothing is filtered out only after merging.
    """
    settings = get_settings()
    if settings.retrieval_mode == "vector":
        ranked = vector_search(
            db, context, vector, for_external_ai=for_external_ai, limit=settings.retrieval_top_k
        )
    else:
        limit = settings.retrieval_candidates
        ranked = keyword_search(
            db, context, question, vector, for_external_ai=for_external_ai, limit=limit
        )
        if settings.retrieval_mode == "hybrid":
            closest = vector_search(
                db, context, vector, for_external_ai=for_external_ai, limit=limit
            )
            ranked = merge_rankings(closest, ranked, settings.retrieval_rrf_k)
    related = [c for c in ranked if c.similarity >= settings.retrieval_min_similarity]
    return related[: settings.retrieval_top_k]


def vector_search(
    db: Session, context: OrgContext, vector: list[float], *, for_external_ai: bool, limit: int
) -> list[RetrievedChunk]:
    """The chunks closest in meaning to the question, closest first."""
    # Compare with every permitted chunk instead of using the vector index. That index covers all
    # tenants and is approximate: when PostgreSQL uses it, a small organization's chunks can be
    # missed completely next to a large one. The "+ 0" keeps it from being chosen. See ADR 0008.
    distance = DocumentChunk.embedding.cosine_distance(vector) + 0
    rows = db.execute(
        _permitted_chunks(context, distance, for_external_ai=for_external_ai)
        .order_by(distance)
        .limit(limit)
    )
    return [
        RetrievedChunk(*row[:5], similarity=1 - row.distance, vector_rank=rank)
        for rank, row in enumerate(rows, 1)
    ]


def keyword_search(
    db: Session,
    context: OrgContext,
    question: str,
    vector: list[float],
    *,
    for_external_ai: bool,
    limit: int,
) -> list[RetrievedChunk]:
    """The chunks sharing the most words with the question, best first. May be empty.

    The vector is not used to find chunks. It only puts chunks with equal scores in a fixed order,
    and gives every chunk a similarity, which `search` needs for its limit.
    """
    query = _any_word_of(question)
    score = func.ts_rank(DocumentChunk.content_tsv, query)
    distance = DocumentChunk.embedding.cosine_distance(vector) + 0
    rows = db.execute(
        _permitted_chunks(context, distance, for_external_ai=for_external_ai)
        .where(DocumentChunk.content_tsv.bool_op("@@")(query))
        .order_by(score.desc(), distance)
        .limit(limit)
    )
    return [
        RetrievedChunk(*row[:5], similarity=1 - row.distance, keyword_rank=rank)
        for rank, row in enumerate(rows, 1)
    ]


def _permitted_chunks(
    context: OrgContext, distance: ColumnElement[float], *, for_external_ai: bool
) -> Select:
    """The start of BOTH searches: only chunks that this organization may use for this purpose."""
    return (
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
    )


def _any_word_of(question: str) -> ColumnElement:
    """A text search query that matches chunks containing at least one word of the question.

    PostgreSQL's ready-made functions want ALL words, which a whole question almost never gets.
    So each word becomes its own query, and these are joined with "|" (or). `phraseto_tsquery`
    treats its input as plain text, so signs like "!" or "&" in a question have no effect, and it
    keeps the parts of a code such as E-207 together. Words like "the" give an empty query.
    """
    word = func.unnest(cast(question.split(), ARRAY(Text))).column_valued("word")
    words = select(phraseto_tsquery("english", word).label("query")).distinct().subquery()
    return (
        select(cast(func.string_agg(cast(words.c.query, Text), " | "), TSQUERY))
        .where(func.numnode(words.c.query) > 0)
        .scalar_subquery()
    )


def merge_rankings(
    by_meaning: list[RetrievedChunk], by_words: list[RetrievedChunk], k: int
) -> list[RetrievedChunk]:
    """Merge two rankings with Reciprocal Rank Fusion (RRF): score = sum of 1 / (k + rank).

    Only positions count. The scores of the two searches have different scales, so adding those up
    would be meaningless. A chunk found by both searches gets two parts and so tends to win.
    """
    merged = {chunk.chunk_id: chunk for chunk in by_meaning}
    for chunk in by_words:
        known = merged.get(chunk.chunk_id)
        merged[chunk.chunk_id] = replace(known, keyword_rank=chunk.keyword_rank) if known else chunk

    def score(chunk: RetrievedChunk) -> float:
        ranks = (chunk.vector_rank, chunk.keyword_rank)
        return sum(1 / (k + rank) for rank in ranks if rank is not None)

    # Equal scores are common (first in one list, first in the other): prefer the closer meaning.
    return sorted(merged.values(), key=lambda c: (score(c), c.similarity), reverse=True)


def read_document(db: Session, context: OrgContext, document_id: UUID) -> list[RetrievedChunk]:
    """All chunks of one document in their order. Nothing is compared, so `similarity` is just 1."""
    rows = db.execute(
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.page_number,
            DocumentChunk.content,
            Document.external_ai_allowed,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == context.organization_id,
            Document.organization_id == context.organization_id,
            Document.id == document_id,
        )
        .order_by(DocumentChunk.chunk_index)
    )
    return [RetrievedChunk(*row, similarity=1.0) for row in rows]


def drop_revoked(
    db: Session, context: OrgContext, chunks: list[RetrievedChunk]
) -> list[RetrievedChunk]:
    """Keep only chunks whose document may be sent to an external provider right now.

    Call it in a new transaction, just before sending. The condition is written out here instead
    of reusing `_searchable`, so that one mistake cannot disable both checks.
    """
    allowed = set(
        db.scalars(
            select(Document.id).where(
                Document.organization_id == context.organization_id,
                Document.id.in_({chunk.document_id for chunk in chunks}),
                Document.external_ai_allowed.is_(True),
            )
        )
    )
    return [chunk for chunk in chunks if chunk.document_id in allowed]


def document_titles(
    db: Session, context: OrgContext, chunks: list[RetrievedChunk]
) -> dict[UUID, str]:
    """The title of each chunk's document, taken from the first line of its text.

    Only the first chunk of a document contains its title. Without it, a later one can be
    misunderstood: "full salary for six weeks", but in which country? The filename is not used,
    because it may contain a person's name that the text does not.
    """
    first_chunks = db.execute(
        select(DocumentChunk.document_id, DocumentChunk.content).where(
            DocumentChunk.organization_id == context.organization_id,
            DocumentChunk.document_id.in_({chunk.document_id for chunk in chunks}),
            DocumentChunk.chunk_index == 0,
        )
    )
    titles = {document_id: find_title(content) for document_id, content in first_chunks}
    return {document_id: title for document_id, title in titles.items() if title}


def documents_version(db: Session, context: OrgContext, *, for_external_ai: bool) -> str:
    """A value that changes whenever a question would search other documents than before.

    It is read from the database each time, so no code that changes documents has to announce it.
    A document's file never changes; its ID and what produced its chunks say everything.
    """
    rows = db.execute(
        select(Document.id, Document.index_version)
        .where(_searchable(context, for_external_ai=for_external_ai))
        .order_by(Document.id)
    )
    return hashlib.sha256("\n".join(f"{row[0]} {row[1]}" for row in rows).encode()).hexdigest()


def all_searchable(
    db: Session, context: OrgContext, chunk_ids: set[UUID], *, for_external_ai: bool
) -> bool:
    """Whether a new question could still find every one of these chunks."""
    found = db.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == context.organization_id,
            DocumentChunk.id.in_(chunk_ids),
            _searchable(context, for_external_ai=for_external_ai),
        )
    )
    return found == len(chunk_ids)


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


def count_by_consent(db: Session, context: OrgContext) -> tuple[int, int]:
    """Documents that could be searched: those allowed for external AI, and those not allowed."""
    allowed, not_allowed = db.execute(
        select(
            func.count().filter(Document.external_ai_allowed.is_(True)),
            func.count().filter(Document.external_ai_allowed.is_(False)),
        ).where(_searchable(context, for_external_ai=False))
    ).one()
    return allowed, not_allowed
