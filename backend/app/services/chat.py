"""Conversations, and answering a question from the organization's documents.

Each question is answered on its own: earlier messages are not sent to the model. They could
contain text from a document whose consent has been withdrawn since, or an answer made while a
local model was in use.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError, ServiceUnavailableError
from app.core.request_context import get_correlation_id
from app.llm import LLMError, LLMProvider, LLMResponse
from app.models import (
    CacheResult,
    Conversation,
    Document,
    DocumentChunk,
    Message,
    MessageRole,
    UsageLog,
    UsageOutcome,
)
from app.security.dependencies import OrgContext
from app.services.answer_cache import AnswerCache, Lookup, SavedAnswer, answer_version
from app.services.embeddings import Embedder
from app.services.grounding import CitationError, build_request, check_answer
from app.services.retrieval import (
    RetrievedChunk,
    all_searchable,
    count_by_consent,
    documents_version,
    drop_revoked,
    search,
)

logger = logging.getLogger(__name__)

NOT_SUPPORTED_ANSWER = "I could not find an answer to this in the documents I searched."
NOTHING_ALLOWED_ANSWER = (
    "I did not search any documents, because external AI is not allowed for them. "
    'An owner or admin can turn on "Allow external AI" on the Documents page.'
)

ERROR_MESSAGES = {
    "model_quota_exceeded": "The AI provider's usage limit is reached. Please try again later.",
    "model_timeout": "The AI model took too long to answer. Please try again.",
    "model_request_too_large": "The question and its passages are too long for the AI model.",
    "model_declined": "The AI model declined to answer this question.",
    "model_incomplete": "The AI model's answer was cut off. Please ask a more specific question.",
    "model_misconfigured": "The AI model is not set up correctly. Please contact an administrator.",
    "model_unavailable": "The AI model is temporarily unavailable. Please try again.",
    "model_unverified": "The AI model's answer could not be verified, so it is not shown. "
    "Please try again.",
}


@dataclass(frozen=True)
class Citation:
    number: int
    document_id: uuid.UUID
    filename: str | None  # None once the document is deleted
    page_number: int | None
    snippet: str | None  # the whole passage; None once the document is deleted or processed again


@dataclass(frozen=True)
class MessageView:
    message: Message
    citations: list[Citation]


# --- Conversations --------------------------------------------------------------------------------


def create_conversation(db: Session, context: OrgContext, title: str) -> Conversation:
    conversation = Conversation(
        organization_id=context.organization_id, user_id=context.user_id, title=title
    )
    db.add(conversation)
    db.commit()
    return conversation


def list_conversations(db: Session, context: OrgContext, limit: int) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(
                Conversation.organization_id == context.organization_id,
                Conversation.user_id == context.user_id,
            )
            .order_by(Conversation.created_at.desc())
            .limit(limit)
        )
    )


def _get_conversation(
    db: Session, context: OrgContext, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    """`lock` keeps others from changing or deleting it until the end of the transaction."""
    query = select(Conversation).where(
        Conversation.organization_id == context.organization_id,
        Conversation.user_id == context.user_id,
        Conversation.id == conversation_id,
    )
    if lock:
        query = query.with_for_update(key_share=True).execution_options(populate_existing=True)
    conversation = db.scalar(query)
    if conversation is None:
        raise NotFoundError("conversation_not_found", "Conversation not found.")
    return conversation


def rename_conversation(
    db: Session, context: OrgContext, conversation_id: uuid.UUID, title: str
) -> Conversation:
    conversation = _get_conversation(db, context, conversation_id, lock=True)
    conversation.title = title
    db.commit()
    return conversation


def delete_conversation(db: Session, context: OrgContext, conversation_id: uuid.UUID) -> None:
    """The database deletes the messages with it. The usage log stays: it contains no text."""
    db.delete(_get_conversation(db, context, conversation_id, lock=True))
    db.commit()


def list_messages(
    db: Session, context: OrgContext, conversation_id: uuid.UUID
) -> list[MessageView]:
    _get_conversation(db, context, conversation_id)
    messages = list(
        db.scalars(
            select(Message)
            .where(
                Message.organization_id == context.organization_id,
                Message.conversation_id == conversation_id,
            )
            .order_by(Message.created_at)
        )
    )
    return _with_citations(db, context, messages)


def _with_citations(db: Session, context: OrgContext, messages: list[Message]) -> list[MessageView]:
    """Look up what each citation points to now."""
    references = [reference for message in messages for reference in message.citations]
    filenames = dict(
        db.execute(
            select(Document.id, Document.filename).where(
                Document.organization_id == context.organization_id,
                Document.id.in_({uuid.UUID(r["document_id"]) for r in references}),
            )
        ).all()
    )
    contents = dict(
        db.execute(
            select(DocumentChunk.id, DocumentChunk.content).where(
                DocumentChunk.organization_id == context.organization_id,
                DocumentChunk.id.in_({uuid.UUID(r["chunk_id"]) for r in references}),
            )
        ).all()
    )

    def resolve(reference: dict) -> Citation:
        document_id = uuid.UUID(reference["document_id"])
        return Citation(
            number=reference["number"],
            document_id=document_id,
            filename=filenames.get(document_id),
            page_number=reference["page_number"],
            snippet=contents.get(uuid.UUID(reference["chunk_id"])),
        )

    return [MessageView(m, [resolve(r) for r in m.citations]) for m in messages]


# --- Answering ------------------------------------------------------------------------------------


def ask(
    db: Session,
    context: OrgContext,
    conversation_id: uuid.UUID,
    question: str,
    *,
    embedder: Embedder,
    llm: LLMProvider,
    settings: Settings,
    cache: AnswerCache | None = None,
) -> list[MessageView]:
    """Answer a question and store both messages. Stores neither if the model fails.

    Without a `cache`, no earlier answer is reused and this one is not kept for later.
    """
    _get_conversation(db, context, conversation_id)
    asked_at = datetime.now(UTC)

    started = time.perf_counter()
    vectors: list[list[float]] = []

    def embed() -> list[float]:
        if not vectors:
            vectors.append(next(embedder.embed([question])))
        return vectors[0]

    def current_version() -> str:
        documents = documents_version(db, context, for_external_ai=llm.is_external)
        return answer_version(documents, llm.name, llm.model, settings)

    version = current_version() if cache else ""
    found = cache.find(context.organization_id, version, question, embed) if cache else Lookup(None)
    if found.answer:
        # The version already covers this. Redis is not protected like PostgreSQL, so the passages
        # are looked up there as well, where another tenant's cannot be found.
        cited_chunks = {uuid.UUID(c["chunk_id"]) for c in found.answer.citations}
        if all_searchable(db, context, cited_chunks, for_external_ai=llm.is_external):
            return _reuse(db, context, conversation_id, question, asked_at, llm, found, started)
        found = Lookup(CacheResult.MISS)

    vector = embed()
    chunks = search(db, context, question, vector, for_external_ai=llm.is_external)
    no_answer = NOT_SUPPORTED_ANSWER
    if llm.is_external:
        # Consent may have been withdrawn, or a document deleted, since the search. A new
        # transaction sees every change committed until now. Everything below (source numbers,
        # usage log, citations) uses only what is left.
        db.commit()
        chunks = drop_revoked(db, context, chunks)
        no_answer = _no_answer(*count_by_consent(db, context))
    usage = UsageLog(
        organization_id=context.organization_id,
        user_id=context.user_id,
        request_id=get_correlation_id(),
        provider=llm.name,
        model=llm.model,
        retrieval_ms=_milliseconds_since(started),
        retrieved=[
            {
                "chunk_id": str(c.chunk_id),
                "similarity": round(c.similarity, 4),
                "vector_rank": c.vector_rank,
                "keyword_rank": c.keyword_rank,
            }
            for c in chunks
        ],
        cache_result=found.result,
        cache_similarity=found.similarity,
    )
    # End the transaction: a model can take many seconds, and waiting requests would otherwise
    # keep all database connections busy. No lock is held either, so consent withdrawn from here
    # on counts from the next question.
    db.commit()

    answer, cited = no_answer, []
    if not chunks:
        usage.outcome = UsageOutcome.NO_EVIDENCE  # nothing to send, so nothing is sent
    else:
        request = build_request(question, chunks, is_external=llm.is_external)
        started = time.perf_counter()
        try:
            response = llm.generate(request)
        except LLMError as exc:
            usage.model_ms = _milliseconds_since(started)
            raise _failed(db, usage, exc.code) from exc
        usage.model_ms = _milliseconds_since(started)
        usage.prompt_tokens = response.input_tokens
        usage.completion_tokens = response.output_tokens
        usage.estimated_cost_usd = estimate_cost(response, settings)
        try:
            checked = check_answer(response.text, len(chunks))
        except CitationError:
            # "from None": the rejected text must not get into a log through this error.
            raise _failed(db, usage, "model_unverified") from None
        usage.outcome = UsageOutcome.ANSWERED if checked else UsageOutcome.UNSUPPORTED
        if checked:
            answer, cited = checked

    messages = [
        _message(context, conversation_id, MessageRole.USER, question, asked_at),
        _message(context, conversation_id, MessageRole.ASSISTANT, answer, datetime.now(UTC)),
    ]
    messages[1].citations = [_reference(number, chunks[number - 1]) for number in cited]
    _store(db, context, conversation_id, usage, messages)
    # Kept only if no document or consent has changed since the search.
    if cache and usage.outcome == UsageOutcome.ANSWERED and found.result != CacheResult.ERROR:
        saved = SavedAnswer(answer, messages[1].citations)
        if current_version() == version:
            cache.save(context.organization_id, version, question, vector, saved)
    return _with_citations(db, context, messages)


def _reuse(
    db: Session,
    context: OrgContext,
    conversation_id: uuid.UUID,
    question: str,
    asked_at: datetime,
    llm: LLMProvider,
    found: Lookup,
    started: float,
) -> list[MessageView]:
    """Answer with an earlier answer. No model is called, so there are no tokens to log."""
    messages = [
        _message(context, conversation_id, MessageRole.USER, question, asked_at),
        _message(
            context, conversation_id, MessageRole.ASSISTANT, found.answer.text, datetime.now(UTC)
        ),
    ]
    messages[1].citations = found.answer.citations
    usage = UsageLog(
        organization_id=context.organization_id,
        user_id=context.user_id,
        request_id=get_correlation_id(),
        outcome=UsageOutcome.ANSWERED,
        provider=llm.name,
        model=llm.model,
        retrieval_ms=_milliseconds_since(started),
        retrieved=[],
        cache_result=found.result,
        cache_similarity=found.similarity,
    )
    _store(db, context, conversation_id, usage, messages)
    return _with_citations(db, context, messages)


def _store(
    db: Session,
    context: OrgContext,
    conversation_id: uuid.UUID,
    usage: UsageLog,
    messages: list[Message],
) -> None:
    # Saved first: the model was used, even if the chat was deleted while it was answering.
    db.add(usage)
    db.commit()
    _get_conversation(db, context, conversation_id, lock=True)
    db.add_all(messages)
    db.commit()
    logger.info(
        "question answered",
        extra={
            "outcome": usage.outcome,
            "provider": usage.provider,
            "model": usage.model,
            "chunks": len(usage.retrieved),
            "cache": usage.cache_result,
            "retrieval_ms": usage.retrieval_ms,
            "model_ms": usage.model_ms,
        },
    )


def _no_answer(allowed: int, not_allowed: int) -> str:
    """What to say without an answer, so that the user knows which documents were left out.

    It does not say whether those contain the answer: nobody has looked.
    """
    if not not_allowed:
        return NOT_SUPPORTED_ANSWER
    if not allowed:
        return NOTHING_ALLOWED_ANSWER
    left_out, them = (
        ("1 document was", "it") if not_allowed == 1 else (f"{not_allowed} documents were", "them")
    )
    return (
        f"{NOT_SUPPORTED_ANSWER} {left_out} not searched, because external AI is not allowed "
        f"for {them}."
    )


def _failed(db: Session, usage: UsageLog, code: str) -> ServiceUnavailableError:
    """Log that there is no answer, and return the error for the user. Stores no messages."""
    usage.outcome = UsageOutcome.ERROR
    usage.error_code = code
    db.add(usage)
    db.commit()
    return ServiceUnavailableError(
        code, ERROR_MESSAGES.get(code, ERROR_MESSAGES["model_unavailable"])
    )


def _milliseconds_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _message(
    context: OrgContext,
    conversation_id: uuid.UUID,
    role: MessageRole,
    content: str,
    created_at: datetime,
) -> Message:
    return Message(
        organization_id=context.organization_id,
        conversation_id=conversation_id,
        role=role,
        content=content,
        citations=[],
        created_at=created_at,
    )


def _reference(number: int, chunk: RetrievedChunk) -> dict:
    return {
        "number": number,
        "chunk_id": str(chunk.chunk_id),
        "document_id": str(chunk.document_id),
        "page_number": chunk.page_number,
    }


def estimate_cost(response: LLMResponse, settings: Settings) -> Decimal | None:
    """Cost at the configured prices, or None if a price or a token count is unknown."""
    input_price = settings.llm_input_price_per_million
    output_price = settings.llm_output_price_per_million
    if (
        input_price is None
        or output_price is None
        or response.input_tokens is None
        or response.output_tokens is None
    ):
        return None
    total = response.input_tokens * input_price + response.output_tokens * output_price
    return total / 1_000_000
