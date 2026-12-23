"""The four tools of the workflows. This list is all that a workflow can do.

Our code calls them in a fixed order. The model cannot: it has no way to name a tool, and no tool
runs code, sends SQL, changes a document or contacts anybody except the AI provider.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.llm import LLMRequest
from app.models import StepAction, ToolName
from app.schemas.workflows import Arguments, CompareDocuments, SummarizeDocument
from app.services.citations import make_reference
from app.services.retrieval import document_titles, read_document
from app.workflows.errors import WorkflowError
from app.workflows.execution import Execution
from app.workflows.prompts import (
    DocumentText,
    Source,
    compare_request,
    material,
    notes_request,
    split_into_parts,
    summary_request,
)
from app.workflows.results import Checked, Output, Reference, read_result


@dataclass(frozen=True)
class Tool:
    arguments: type[Arguments]
    run: Callable[[Execution, Any], Any]


def call_tool(run: Execution, name: str, arguments: dict) -> Any:
    """The only way to use a tool: known name, checked arguments, access to every document."""
    tool = TOOLS.get(name)
    if tool is None:
        raise WorkflowError("workflow_failed")
    try:
        checked = tool.arguments.model_validate(arguments)
    except ValidationError:
        raise WorkflowError("workflow_failed") from None  # its message would repeat the arguments
    if checked.documents:
        run.check_documents(checked.documents)
    return tool.run(run, checked)


# --- summarize_document ---------------------------------------------------------------------------


def _summarize_document(run: Execution, arguments: SummarizeDocument) -> Output:
    tool = ToolName.SUMMARIZE_DOCUMENT
    documents = _read(run, tool, arguments.documents)
    given = _prepare(run, tool, documents, topic=None)
    request = summary_request(given.data, from_notes=given.from_notes)
    return _write(run, tool, request, given, "The AI model found nothing to summarize.")


# --- compare_documents ----------------------------------------------------------------------------


def _compare_documents(run: Execution, arguments: CompareDocuments) -> Output:
    """Access to all documents was checked before this starts, and is checked again at each step."""
    tool, topic = ToolName.COMPARE_DOCUMENTS, arguments.topic
    documents = _read(run, tool, arguments.documents)
    given = _prepare(run, tool, documents, topic)
    request = compare_request(given.data, topic, from_notes=given.from_notes)
    about = " about this topic" if topic else " to compare"
    return _write(run, tool, request, given, f"The AI model found nothing{about}.")


# --- What the tools share -------------------------------------------------------------------------


@dataclass(frozen=True)
class Given:
    """What the model that writes the result gets to see."""

    data: dict
    sources: list[Source]  # that it may cite
    from_notes: bool
    gaps: list[str]  # for the reader: parts of which nothing was noted

    @property
    def chunks(self) -> list:
        return [source.chunk for source in self.sources]

    @property
    def numbers(self) -> set[int]:
        return {source.number for source in self.sources}


def _read(run: Execution, tool: ToolName, document_ids: list[UUID]) -> list[DocumentText]:
    """All passages of each document. Their numbers go on from one document to the next."""
    documents = []
    count = 0
    for position, document_id in enumerate(document_ids, 1):
        with run.step(tool, StepAction.READ, document_id=str(document_id)) as log:
            run.check_documents(document_ids)
            chunks = read_document(run.db, run.context, document_id)
            titles = document_titles(run.db, run.context, chunks)
            log.details["passages"] = len(chunks)
        documents.append(
            DocumentText(
                document_id=document_id,
                name=f"Document {position}",
                title=titles.get(document_id),
                sources=[Source(count + n, chunk) for n, chunk in enumerate(chunks, 1)],
            )
        )
        count += len(chunks)
    return documents


def _prepare(
    run: Execution, tool: ToolName, documents: list[DocumentText], topic: str | None
) -> Given:
    """The passages themselves or, if they are too long for one request, notes about them.

    The notes keep the numbers of the passages, so the result can still be checked against them.
    Only passages that a note names can be cited in the result.
    """
    limit = run.limits.part_characters
    if sum(document.characters for document in documents) <= limit:
        sources = [source for document in documents for source in document.sources]
        return Given(material(documents), sources, from_notes=False, gaps=[])

    parts = [(d, part) for d in documents for part in split_into_parts(d.sources, limit)]
    notes: dict[UUID, list[str]] = {document.document_id: [] for document in documents}
    cited: list[Source] = []
    gaps = []
    for index, (document, part) in enumerate(parts, 1):
        with run.step(
            tool,
            StepAction.TAKE_NOTES,
            document_id=str(document.document_id),
            passages=len(part),
            part=index,
            parts=len(parts),
        ) as log:
            answer = run.ask(
                log, notes_request(document, part, topic), [source.chunk for source in part]
            )
            result = read_result(answer, {source.number for source in part})
        if result is None:
            gaps.append(_gap(document, part, topic, several=len(documents) > 1))
            continue
        notes[document.document_id].append(result.text)
        cited += [source for source in part if source.number in result.cited]
    return Given(material(documents, notes), cited, from_notes=True, gaps=gaps)


def _gap(document: DocumentText, part: list[Source], topic: str | None, *, several: bool) -> str:
    where = f" of {document.name}" if several else ""
    about = " about the topic" if topic else ""
    return (
        f"The AI model found nothing important{about} in passages {part[0].number} to "
        f"{part[-1].number}{where}, so they are not covered."
    )


def _write(
    run: Execution, tool: ToolName, request: LLMRequest, given: Given, if_nothing: str
) -> Output:
    """Let the model write the result, and check it."""
    if not given.sources:  # there are only parts of which nothing was noted
        return Output(sections=[], citations=[], notes=[if_nothing])
    with run.step(tool, StepAction.WRITE, passages=len(given.sources)) as log:
        result = read_result(run.ask(log, request, given.chunks), given.numbers)
    if result is None:
        return Output(sections=[], citations=[], notes=[if_nothing])
    return _output(result, given.sources, given.gaps)


def _output(result: Checked, sources: list[Source], notes: list[str]) -> Output:
    if result.left_out:
        what = "1 section" if result.left_out == 1 else f"{result.left_out} sections"
        notes = [*notes, f"{what} left out, because the AI model named no source."]
    return Output(
        sections=result.sections,
        citations=[
            Reference(**make_reference(source.number, source.chunk))
            for source in sources
            if source.number in result.cited
        ],
        notes=notes,
    )


TOOLS: dict[str, Tool] = {
    ToolName.SUMMARIZE_DOCUMENT: Tool(SummarizeDocument, _summarize_document),
    ToolName.COMPARE_DOCUMENTS: Tool(CompareDocuments, _compare_documents),
}
