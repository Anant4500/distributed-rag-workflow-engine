import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models import MessageRole

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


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
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class CitationResponse(BaseModel):
    number: int
    document_id: uuid.UUID
    filename: str | None
    page_number: int | None
    snippet: str | None


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    citations: list[CitationResponse]
    created_at: datetime


class AIInfoResponse(BaseModel):
    """What happens to a question, so that the UI can warn people before they ask."""

    provider: str
    model: str
    is_external: bool
    is_free_tier: bool
    searchable_documents: int
    excluded_documents: int
