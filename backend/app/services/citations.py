"""References from a generated text to the passages it cites.

Only IDs are stored. The filename and the passage are looked up each time they are shown, so they
disappear together with the document.
"""

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.security.dependencies import OrgContext
from app.services.retrieval import RetrievedChunk


@dataclass(frozen=True)
class Citation:
    number: int
    document_id: uuid.UUID
    filename: str | None  # None once the document is deleted
    page_number: int | None
    snippet: str | None  # the whole passage; None once the document is deleted or processed again


def make_reference(number: int, chunk: RetrievedChunk) -> dict:
    """What is stored for one citation."""
    return {
        "number": number,
        "chunk_id": str(chunk.chunk_id),
        "document_id": str(chunk.document_id),
        "page_number": chunk.page_number,
    }


def find_filenames(
    db: Session, context: OrgContext, document_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(Document.id, Document.filename).where(
            Document.organization_id == context.organization_id, Document.id.in_(set(document_ids))
        )
    )
    return {document_id: filename for document_id, filename in rows}


def citation_reader(
    db: Session, context: OrgContext, references: Iterable[dict]
) -> Callable[[dict], Citation]:
    """Look up what all these references point to now. The result turns each into a citation."""
    references = list(references)
    filenames = find_filenames(db, context, {uuid.UUID(r["document_id"]) for r in references})
    rows = db.execute(
        select(DocumentChunk.id, DocumentChunk.content).where(
            DocumentChunk.organization_id == context.organization_id,
            DocumentChunk.id.in_({uuid.UUID(r["chunk_id"]) for r in references}),
        )
    )
    contents = {chunk_id: content for chunk_id, content in rows}

    def read(reference: dict) -> Citation:
        document_id = uuid.UUID(reference["document_id"])
        return Citation(
            number=reference["number"],
            document_id=document_id,
            filename=filenames.get(document_id),
            page_number=reference["page_number"],
            snippet=contents.get(uuid.UUID(reference["chunk_id"])),
        )

    return read
