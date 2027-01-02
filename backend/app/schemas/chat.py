import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models import MessageRole
from app.schemas.names import Storable
from app.services.routing import Command

Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), Storable
]


class ConversationCreate(BaseModel):
    title: Title


class ConversationUpdate(BaseModel):
    title: Title


class ConversationResponse(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime


class QuestionCreate(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), Storable
    ]


class CitationResponse(BaseModel):
    number: int
    document_id: uuid.UUID
    filename: str | None
    page_number: int | None
    snippet: str | None


class AuthorResponse(BaseModel):
    provider: str
    model: str
    reused: bool
    fallback_from: str | None
    check_failed: bool


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    citations: list[CitationResponse]
    author: AuthorResponse | None
    created_at: datetime


class AIInfoResponse(BaseModel):
    """What happens to a question, so that the UI can warn people before they ask."""

    provider: str
    model: str
    # The backup. Null if there is only one model.
    second_provider: str | None
    second_model: str | None
    is_external: bool
    is_free_tier: bool
    searchable_documents: int
    excluded_documents: int
    commands: list[Command]
