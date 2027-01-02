"""Conversations, and answering a question from the organization's documents.

Each question is answered on its own: earlier messages are not sent to the model. They could
contain text from a document whose consent has been withdrawn since, or an answer made while a
local model was in use.
"""

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache as remember

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    AppError,
    NotFoundError,
    ServiceUnavailableError,
    TooManyRequestsError,
)
from app.core.request_context import get_correlation_id
from app.llm import LLMError, LLMProvider, LLMRequest, estimate_cost, is_any_external
from app.models import (
    CacheResult,
    CheckResult,
    Conversation,
    Message,
    MessageRole,
    UsageLog,
    UsageOutcome,
)
from app.security.dependencies import OrgContext
from app.services.answer_cache import AnswerCache, Lookup, SavedAnswer, answer_version
from app.services.budgets import (
    AI_BUDGET_MESSAGE,
    AI_BUDGET_REACHED,
    seconds_until_tomorrow,
    take_ai_request,
)
from app.services.citations import Citation, citation_reader, make_reference
from app.services.claim_check import (
    UnreadableVerdictError,
    build_check,
    read_verdicts,
    remove_statements,
)
from app.services.embeddings import Embedder
from app.services.grounding import CitationError, build_request, check_answer
from app.services.retrieval import (
    RetrievedChunk,
    all_searchable,
    count_by_consent,
    document_titles,
    documents_version,
    drop_revoked,
    search,
)
from app.services.routing import Command, choose_model, split_command

logger = logging.getLogger(__name__)

NOT_SUPPORTED_ANSWER = "I could not find an answer to this in the documents I searched."
NOTHING_ALLOWED_ANSWER = (
    "I did not search any documents, because external AI is not allowed for them. "
    'An owner or admin can turn on "Allow external AI" on the Documents page.'
)

ERROR_MESSAGES = {
    AI_BUDGET_REACHED: AI_BUDGET_MESSAGE,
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


# Busy, too slow or down: another model may well have an answer. In all other cases it gets no try,
# so that a wrong key or an answer that failed the check is noticed and not hidden.
BACKUP_HELPS = {"model_quota_exceeded", "model_timeout", "model_unavailable"}
FIRST_TRY_SHARE = 2 / 3  # of LLM_TIMEOUT_SECONDS, if there is a backup
CHECK_SECONDS = 20  # at most for the second check, within what is left of LLM_TIMEOUT_SECONDS


@dataclass(frozen=True)
class Author:
    """Where an answer comes from."""

    provider: str
    model: str
    reused: bool  # an earlier answer, so no model was called this time
    fallback_from: str | None  # the model that was asked first, but was not available
    check_failed: bool  # the second check was on, but there was no verdict


@dataclass(frozen=True)
class MessageView:
    message: Message
    citations: list[Citation]
    author: Author | None  # None for questions, "not found", and answers older than this feature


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
    return _views(db, context, messages)


def _views(db: Session, context: OrgContext, messages: list[Message]) -> list[MessageView]:
    """Look up what each citation points to now, and which model wrote each answer."""
    read = citation_reader(db, context, [r for message in messages for r in message.citations])

    # An answer and its row in the usage log have the same ID.
    authors = {
        usage.id: Author(
            provider=usage.provider,
            model=usage.model,
            reused=usage.cache_result in (CacheResult.EXACT, CacheResult.SEMANTIC),
            fallback_from=usage.fallback_from,
            check_failed=usage.check_result == CheckResult.FAILED,
        )
        for usage in db.scalars(
            select(UsageLog).where(
                UsageLog.organization_id == context.organization_id,
                UsageLog.id.in_([m.id for m in messages if m.role == MessageRole.ASSISTANT]),
                UsageLog.outcome == UsageOutcome.ANSWERED,
            )
        )
    }
    return [MessageView(m, [read(r) for r in m.citations], authors.get(m.id)) for m in messages]


# --- Answering ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Evidence:
    """What may be sent to a model for a question, as checked a moment ago."""

    chunks: list[RetrievedChunk]
    titles: dict[uuid.UUID, str]
    no_answer: str  # what to say if these passages do not answer the question
    refused: LLMError | None  # there is no budget for a request


@dataclass(frozen=True)
class _Turn:
    """One question, with everything that stays the same whichever model answers it."""

    db: Session
    context: OrgContext
    command: Command | None
    question: str
    embed: Callable[[], list[float]]  # calculated only if it is needed, and only once
    is_external: bool

    def current_documents(self) -> str:
        return documents_version(self.db, self.context, for_external_ai=self.is_external)

    def find_saved(self, cache: AnswerCache, version: str) -> Lookup:
        found = cache.find(self.context.organization_id, version, self.question, self.embed)
        if found.answer:
            # The version already covers this. Redis is not protected like PostgreSQL, so the
            # passages are looked up there as well, where another tenant's cannot be found.
            cited_chunks = {uuid.UUID(c["chunk_id"]) for c in found.answer.citations}
            if not all_searchable(
                self.db, self.context, cited_chunks, for_external_ai=self.is_external
            ):
                return Lookup(CacheResult.MISS)
        return found

    def find_evidence(self, model: LLMProvider, known: list[RetrievedChunk] | None) -> _Evidence:
        """`known` are the passages that were found for the first model, if this is the second."""
        db, context = self.db, self.context
        chunks = known
        if chunks is None:
            chunks = search(
                db, context, self.question, self.embed(), for_external_ai=self.is_external
            )
        no_answer = NOT_SUPPORTED_ANSWER
        refused: LLMError | None = None
        if self.is_external:
            if chunks:
                # Before the check of consent, which must be the last one.
                refused = _take_ai_request(db, context, model)
            # Consent may have been withdrawn, or a document deleted, since the search. A new
            # transaction sees every change committed until now. Everything that follows (source
            # numbers, usage log, citations) uses only what is left.
            db.commit()
            chunks = drop_revoked(db, context, chunks)
            no_answer = _no_answer(*count_by_consent(db, context))
        # After that check, so that no title of a withdrawn document is sent either.
        titles = document_titles(db, context, chunks)
        return _Evidence(chunks, titles, no_answer, refused)


def ask(
    db: Session,
    context: OrgContext,
    conversation_id: uuid.UUID,
    text: str,
    *,
    embedder: Embedder,
    llm: LLMProvider,
    settings: Settings,
    second_llm: LLMProvider | None = None,
    cache: AnswerCache | None = None,
) -> list[MessageView]:
    """Answer a question and store both messages. Stores neither if no model can answer.

    `text` can start with a command. Without a `cache`, no earlier answer is reused and this one is
    not kept for later.
    """
    _get_conversation(db, context, conversation_id)
    command, question = split_command(text)
    route = choose_model(
        command, question, llm, second_llm, use_rules=settings.llm_routing == "rules"
    )
    model, backup = route.model, route.backup
    asked_at = datetime.now(UTC)
    started = time.perf_counter()
    turn = _Turn(
        db,
        context,
        command,
        question,
        embed=remember(lambda: next(embedder.embed([question]))),
        is_external=is_any_external(model, backup),
    )
    documents = turn.current_documents() if cache else ""
    chunks: list[RetrievedChunk] | None = None
    deadline: float | None = None
    fallback_from: str | None = None

    # At most two rounds. The second one is for the backup, and starts at the end of the first.
    while True:
        version = answer_version(documents, model.name, model.model, settings, command)
        found = turn.find_saved(cache, version) if cache else Lookup(None)
        evidence = None if found.answer else turn.find_evidence(model, chunks)
        chunks = evidence.chunks if evidence else []
        usage = UsageLog(
            id=uuid.uuid4(),
            organization_id=context.organization_id,
            user_id=context.user_id,
            request_id=get_correlation_id(),
            provider=model.name,
            model=model.model,
            retrieval_ms=_milliseconds_since(started),
            retrieved=[_retrieved(chunk) for chunk in chunks],
            cache_result=found.result,
            cache_similarity=found.similarity,
            route_reason=route.reason,
            fallback_from=fallback_from,
        )
        # End the transaction: a model can take many seconds, and waiting requests would otherwise
        # keep all database connections busy. No lock is held either, so consent withdrawn from
        # here on counts from the next question.
        db.commit()

        if found.answer:
            # No model is called, so there are no tokens to log.
            usage.outcome = UsageOutcome.ANSWERED
            answer, citations = found.answer.text, found.answer.citations
            break
        if not chunks:
            usage.outcome = UsageOutcome.NO_EVIDENCE  # nothing to send, so nothing is sent
            answer, citations = evidence.no_answer, []
            break

        request = build_request(
            question,
            chunks,
            is_external=turn.is_external,
            command=command,
            titles=evidence.titles,
        )
        # Both tries share one limit. The first must leave some time for the second.
        now = time.perf_counter()
        deadline = deadline or now + settings.llm_timeout_seconds
        seconds = (deadline - now) * (FIRST_TRY_SHARE if backup else 1)
        try:
            if evidence.refused:
                raise evidence.refused
            checked = _generate(
                model, replace(request, timeout_seconds=max(seconds, 0.1)), usage, settings, chunks
            )
        except CitationError:
            # "from None": the rejected text must not get into a log through this error. The backup
            # is not asked: this model was available, it only gave a bad answer.
            raise _failed(db, usage, "model_unverified") from None
        except LLMError as exc:
            error = _failed(db, usage, exc.code)
            if backup is None or exc.code not in BACKUP_HELPS:
                raise error from exc
            logger.warning(
                "asking the backup model",
                extra={"provider": model.name, "error_code": exc.code, "backup": backup.name},
            )
            fallback_from, model, backup = model.model, backup, None
            started = time.perf_counter()
            if cache and turn.current_documents() != documents:
                cache = None  # the passages found above no longer belong to one version
            continue
        # The test mode only quotes, so there is nothing to check.
        if checked and settings.answer_check == "on" and model.is_external:
            seconds = min(deadline - time.perf_counter(), CHECK_SECONDS)
            checked = _double_check(
                db, context, model, request, checked, usage, settings, chunks, seconds
            )
        usage.outcome = UsageOutcome.ANSWERED if checked else UsageOutcome.UNSUPPORTED
        answer, cited = checked or (evidence.no_answer, [])
        citations = [make_reference(number, chunks[number - 1]) for number in cited]
        break

    messages = [
        _message(context, conversation_id, MessageRole.USER, text, asked_at),
        _message(context, conversation_id, MessageRole.ASSISTANT, answer, datetime.now(UTC)),
    ]
    messages[1].id = usage.id  # so that the chat can show which model wrote this answer
    messages[1].citations = citations
    _store(db, context, conversation_id, usage, messages)
    # Kept only if no document or consent has changed since the search. An answer without a verdict
    # is not kept: the next person who asks may get a checked one.
    is_new = (
        usage.outcome == UsageOutcome.ANSWERED
        and not found.answer
        and usage.check_result != CheckResult.FAILED
    )
    if (
        cache
        and is_new
        and found.result != CacheResult.ERROR
        and turn.current_documents() == documents
    ):
        saved = SavedAnswer(answer, citations)
        cache.save(context.organization_id, version, question, turn.embed(), saved)
    return _views(db, context, messages)


def _take_ai_request(
    db: Session, context: OrgContext, model: LLMProvider, *, unsaved: int = 0
) -> LLMError | None:
    """Use up one request of the budgets. Returns the reason if there is none left."""
    try:
        take_ai_request(db, context, model, unsaved=unsaved)
    except LLMError as exc:
        return exc
    return None


def _generate(
    model: LLMProvider,
    request: LLMRequest,
    usage: UsageLog,
    settings: Settings,
    chunks: list[RetrievedChunk],
) -> tuple[str, list[int]] | None:
    """Ask a model once and check its answer. Writes time, tokens and cost into `usage`."""
    started = time.perf_counter()
    try:
        response = model.generate(request)
    finally:
        usage.model_ms = _milliseconds_since(started)
    usage.prompt_tokens = response.input_tokens
    usage.completion_tokens = response.output_tokens
    usage.estimated_cost_usd = estimate_cost(response, settings, model.name)
    return check_answer(response.text, len(chunks))


def _double_check(
    db: Session,
    context: OrgContext,
    model: LLMProvider,
    request: LLMRequest,
    checked: tuple[str, list[int]],
    usage: UsageLog,
    settings: Settings,
    chunks: list[RetrievedChunk],
    seconds: float,
) -> tuple[str, list[int]] | None:
    """Let the model judge its own answer, and leave out what has no support in the sources.

    Without a verdict the answer stays as it is, and the chat says that it was not double-checked.
    Returns None if nothing useful is left.
    """
    answer, _ = checked
    usage.check_result = CheckResult.FAILED  # until there is a verdict
    # The request for the answer is stored only at the end, so it is added here.
    has_budget = seconds >= 1 and _take_ai_request(db, context, model, unsaved=1) is None
    # The same passages are sent again. Consent may have been withdrawn while the model answered.
    db.commit()
    all_allowed = len(drop_revoked(db, context, chunks)) == len(chunks)
    db.commit()  # no database connection is kept busy during the call
    if not has_budget or not all_allowed:
        logger.warning("answer not double-checked", extra={"provider": model.name})
        return checked
    started = time.perf_counter()
    try:
        check = replace(build_check(request, answer), timeout_seconds=seconds)
        response = model.generate(check)
        usage.check_prompt_tokens = response.input_tokens
        usage.check_completion_tokens = response.output_tokens
        cost = estimate_cost(response, settings, model.name)
        if cost is None or usage.estimated_cost_usd is None:
            usage.estimated_cost_usd = None
        else:
            usage.estimated_cost_usd += cost
        unsupported = read_verdicts(response.text, check)
    except (LLMError, UnreadableVerdictError) as exc:
        code = exc.code if isinstance(exc, LLMError) else "unreadable_verdict"
        logger.warning(
            "answer not double-checked", extra={"provider": model.name, "error_code": code}
        )
        return checked
    finally:
        usage.check_ms = _milliseconds_since(started)
    usage.check_result = CheckResult.REMOVED if unsupported else CheckResult.PASSED
    return remove_statements(answer, unsupported, len(chunks))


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
            "route": usage.route_reason,
            "fallback_from": usage.fallback_from,
            "retrieval_ms": usage.retrieval_ms,
            "model_ms": usage.model_ms,
            "check": usage.check_result,
            "check_ms": usage.check_ms,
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


def _failed(db: Session, usage: UsageLog, code: str) -> AppError:
    """Log that there is no answer, and return the error for the user. Stores no messages."""
    usage.outcome = UsageOutcome.ERROR
    usage.error_code = code
    db.add(usage)
    db.commit()
    message = ERROR_MESSAGES.get(code, ERROR_MESSAGES["model_unavailable"])
    if code == AI_BUDGET_REACHED:
        return TooManyRequestsError(code, message, seconds_until_tomorrow())
    return ServiceUnavailableError(code, message)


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


def _retrieved(chunk: RetrievedChunk) -> dict:
    return {
        "chunk_id": str(chunk.chunk_id),
        "similarity": round(chunk.similarity, 4),
        "vector_rank": chunk.vector_rank,
        "keyword_rank": chunk.keyword_rank,
    }
