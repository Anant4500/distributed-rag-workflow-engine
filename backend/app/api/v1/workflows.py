"""Start workflows and read their results. A run is visible only to the person who started it."""

from uuid import UUID

from fastapi import APIRouter, status

from app.api.v1.chat import Model
from app.models import WorkflowStep, WorkflowType
from app.schemas.chat import CitationResponse
from app.schemas.workflows import (
    CompareDocuments,
    CreateReport,
    RunDetailResponse,
    RunDocument,
    RunResponse,
    SectionResponse,
    StepResponse,
    SummarizeDocument,
)
from app.security.dependencies import DbSession, MemberContext, RequestLimits
from app.workflows import runs as service
from app.workflows.errors import message

router = APIRouter(prefix="/organizations/{organization_id}", tags=["workflows"])


def _run(view: service.RunView) -> RunResponse:
    run = view.run
    return RunResponse(
        id=run.id,
        type=run.workflow_type,
        status=run.status,
        documents=[
            RunDocument(id=document_id, filename=view.filenames.get(document_id))
            for document_id in service.document_ids(run)
        ],
        topic=run.input.get("topic"),
        error=message(run.error_code),
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


def _step(view: service.RunView, step: WorkflowStep) -> StepResponse:
    details = step.details
    document_id = UUID(details["document_id"]) if "document_id" in details else None
    search = details.get("search")  # its number; the words are private and stored with the run
    return StepResponse(
        position=step.position,
        tool=step.tool,
        action=step.action,
        status=step.status,
        document=RunDocument(id=document_id, filename=view.filenames.get(document_id))
        if document_id
        else None,
        search=(view.run.searches or [])[search - 1] if search else None,
        passages=details.get("passages"),
        part=details.get("part"),
        parts=details.get("parts"),
        provider=step.provider,
        model=step.model,
        prompt_tokens=step.prompt_tokens,
        completion_tokens=step.completion_tokens,
        error=message(step.error_code),
        created_at=step.created_at,
        duration_ms=step.duration_ms,
    )


def _details(view: service.RunView) -> RunDetailResponse:
    output = view.output
    return RunDetailResponse(
        **_run(view).model_dump(),
        steps=[_step(view, step) for step in view.steps],
        sections=[SectionResponse(**s.model_dump()) for s in output.sections] if output else [],
        citations=[CitationResponse(**vars(citation)) for citation in view.citations],
        notes=output.notes if output else [],
    )


@router.post("/workflows/summarize/runs", status_code=status.HTTP_201_CREATED)
def start_summarize(
    body: SummarizeDocument,
    context: MemberContext,
    db: DbSession,
    llm: Model,
    limits: RequestLimits,
) -> RunDetailResponse:
    """Summarize a whole document. A worker does it; read the run again to see how far it is."""
    limits.workflow(context.user_id)
    return _details(service.start_run(db, context, WorkflowType.SUMMARIZE, body, llm))


@router.post("/workflows/compare/runs", status_code=status.HTTP_201_CREATED)
def start_compare(
    body: CompareDocuments,
    context: MemberContext,
    db: DbSession,
    llm: Model,
    limits: RequestLimits,
) -> RunDetailResponse:
    """Compare two or three documents: everything in them, or only what they say about a topic."""
    limits.workflow(context.user_id)
    return _details(service.start_run(db, context, WorkflowType.COMPARE, body, llm))


@router.post("/workflows/report/runs", status_code=status.HTTP_201_CREATED)
def start_report(
    body: CreateReport,
    context: MemberContext,
    db: DbSession,
    llm: Model,
    limits: RequestLimits,
) -> RunDetailResponse:
    """Search all documents for a topic, several times, and write a report with sources."""
    limits.workflow(context.user_id)
    return _details(service.start_run(db, context, WorkflowType.REPORT, body, llm))


@router.get("/workflow-runs")
def list_workflow_runs(context: MemberContext, db: DbSession) -> list[RunResponse]:
    """Your 50 newest workflows in this organization."""
    return [_run(view) for view in service.list_runs(db, context, limit=50)]


@router.get("/workflow-runs/{run_id}")
def read_workflow_run(run_id: UUID, context: MemberContext, db: DbSession) -> RunDetailResponse:
    """One of your workflows with its steps and, when it has finished, its result."""
    return _details(service.get_run(db, context, run_id))


@router.delete("/workflow-runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow_run(run_id: UUID, context: MemberContext, db: DbSession) -> None:
    """Delete your workflow and its result permanently. If it is running, this also stops it."""
    service.delete_run(db, context, run_id)
