"""Arguments of the workflows and their tools, and what the API returns about a run.

The same classes check what a person sends to the API and what a tool is called with. Unknown
fields are refused, so nothing can slip through unnoticed.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.models import JobStatus, StepAction, ToolName, WorkflowType
from app.schemas.chat import CitationResponse


def _different(document_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(document_ids)) != len(document_ids):
        raise ValueError("Choose different documents.")
    return document_ids


# No control characters: a topic is one line, and PostgreSQL cannot store every one of them.
Topic = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
DocumentIds = Annotated[
    list[uuid.UUID], Field(min_length=2, max_length=3), AfterValidator(_different)
]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @property
    def documents(self) -> list[uuid.UUID]:
        """The documents named here. Access to all of them is checked before anything happens."""
        return []


class SearchDocuments(Arguments):
    query: Topic


class SummarizeDocument(Arguments):
    document_id: uuid.UUID

    @property
    def documents(self) -> list[uuid.UUID]:
        return [self.document_id]


class CompareDocuments(Arguments):
    document_ids: DocumentIds
    topic: Topic | None = None  # without one, everything is compared

    @property
    def documents(self) -> list[uuid.UUID]:
        return self.document_ids


class CreateReport(Arguments):
    topic: Topic  # no documents: the search decides which ones fit


class RunDocument(BaseModel):
    id: uuid.UUID
    filename: str | None  # null once the document is deleted


class RunResponse(BaseModel):
    id: uuid.UUID
    type: WorkflowType
    status: JobStatus
    documents: list[RunDocument]  # in the order of "Document 1", "Document 2", ...
    topic: str | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class StepResponse(BaseModel):
    position: int
    tool: ToolName
    action: StepAction
    status: JobStatus
    document: RunDocument | None
    search: str | None  # the words that were searched for
    passages: int | None
    part: int | None  # of a long document that is read in parts
    parts: int | None
    provider: str | None  # null if no model was asked
    model: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    error: str | None
    created_at: datetime
    duration_ms: int | None


class SectionResponse(BaseModel):
    heading: str | None
    text: str


class RunDetailResponse(RunResponse):
    steps: list[StepResponse]
    sections: list[SectionResponse]
    citations: list[CitationResponse]
    notes: list[str]  # what the reader should know, such as parts that are not covered
