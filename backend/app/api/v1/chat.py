"""Questions about an organization's documents. A chat is visible only to its owner."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.llm import LLMProvider, get_llm, get_second_llm
from app.models import Conversation
from app.schemas.chat import (
    AIInfoResponse,
    AuthorResponse,
    CitationResponse,
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
    MessageResponse,
    QuestionCreate,
)
from app.security.dependencies import AppSettings, DbSession, MemberContext, RequestLimits
from app.services import chat as service
from app.services.answer_cache import AnswerCache, get_answer_cache
from app.services.embeddings import Embedder, get_embedder
from app.services.retrieval import count_documents
from app.services.routing import Command

router = APIRouter(prefix="/organizations/{organization_id}", tags=["chat"])
Model = Annotated[LLMProvider, Depends(get_llm)]
SecondModel = Annotated[LLMProvider | None, Depends(get_second_llm)]


def _conversation(conversation: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=conversation.id, title=conversation.title, created_at=conversation.created_at
    )


def _messages(views: list[service.MessageView]) -> list[MessageResponse]:
    return [
        MessageResponse(
            id=view.message.id,
            role=view.message.role,
            content=view.message.content,
            citations=[CitationResponse(**vars(citation)) for citation in view.citations],
            author=AuthorResponse(**vars(view.author)) if view.author else None,
            created_at=view.message.created_at,
        )
        for view in views
    ]


@router.get("/ai-info")
def read_ai_info(
    context: MemberContext, db: DbSession, llm: Model, second: SecondModel, settings: AppSettings
) -> AIInfoResponse:
    is_external = llm.is_external or (second is not None and second.is_external)
    searchable, excluded = count_documents(db, context, for_external_ai=is_external)
    return AIInfoResponse(
        provider=llm.name,
        model=llm.model,
        second_provider=second.name if second else None,
        second_model=second.model if second else None,
        is_external=is_external,
        is_free_tier=is_external and settings.llm_free_tier,
        searchable_documents=searchable,
        excluded_documents=excluded,
        commands=list(Command),
    )


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    body: ConversationCreate, context: MemberContext, db: DbSession
) -> ConversationResponse:
    return _conversation(service.create_conversation(db, context, body.title))


@router.get("/conversations")
def list_conversations(context: MemberContext, db: DbSession) -> list[ConversationResponse]:
    """Your 50 newest conversations in this organization."""
    return [_conversation(c) for c in service.list_conversations(db, context, limit=50)]


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: UUID, body: ConversationUpdate, context: MemberContext, db: DbSession
) -> ConversationResponse:
    return _conversation(service.rename_conversation(db, context, conversation_id, body.title))


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: UUID, context: MemberContext, db: DbSession) -> None:
    """Delete your chat and its messages permanently."""
    service.delete_conversation(db, context, conversation_id)


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: UUID, context: MemberContext, db: DbSession
) -> list[MessageResponse]:
    return _messages(service.list_messages(db, context, conversation_id))


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def ask_question(
    conversation_id: UUID,
    body: QuestionCreate,
    context: MemberContext,
    db: DbSession,
    llm: Model,
    second: SecondModel,
    settings: AppSettings,
    embedder: Annotated[Embedder, Depends(get_embedder)],
    cache: Annotated[AnswerCache, Depends(get_answer_cache)],
    limits: RequestLimits,
) -> list[MessageResponse]:
    """Ask a question, which can start with a command such as "/compare". Returns the stored
    question and its answer."""
    limits.question(context.user_id)
    return _messages(
        service.ask(
            db,
            context,
            conversation_id,
            body.question,
            embedder=embedder,
            llm=llm,
            second_llm=second,
            settings=settings,
            cache=cache,
        )
    )
