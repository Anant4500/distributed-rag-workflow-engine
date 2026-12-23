"""The life of a run: start, claim, work, then finish or fail.

As with documents (see app/services/ingestion.py), the queue message only says "look at run X", and
the row in `workflow_runs` decides what happens. One thing is different: a run is worked on only
ONCE. If it fails or its worker dies, it is not repeated, because each try can use up requests to
the AI provider. The person who started it sees the reason and can start it again.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError, TooManyRequestsError
from app.db.session import get_sessionmaker, tenant_session
from app.llm import LLMProvider
from app.models import JobStatus, ToolName, WorkflowRun, WorkflowStep, WorkflowType
from app.schemas.workflows import Arguments
from app.security.dependencies import OrgContext
from app.services.budgets import AI_BUDGET_REACHED, is_ai_budget_used_up, seconds_until_tomorrow
from app.services.citations import Citation, citation_reader, find_filenames
from app.services.embeddings import Embedder
from app.services.organizations import record_audit
from app.workflows.errors import MESSAGES, RunLostError, WorkflowError
from app.workflows.execution import LEASE, Execution, check_documents, read_context
from app.workflows.limits import LIMITS, Limits
from app.workflows.results import Output
from app.workflows.tools import call_tool

logger = logging.getLogger(__name__)

TASK_NAME = "workflows.run"
# Its own queue and worker, because only this one is given the key of the AI provider. The worker
# that opens uploaded files never has it.
QUEUE = "workflows"
MESSAGE_GRACE = timedelta(minutes=1)  # how long to wait before assuming a message was lost

# Each workflow is one tool, which does its steps in a fixed order.
WORKFLOWS: dict[WorkflowType, ToolName] = {
    WorkflowType.SUMMARIZE: ToolName.SUMMARIZE_DOCUMENT,
    WorkflowType.COMPARE: ToolName.COMPARE_DOCUMENTS,
    WorkflowType.REPORT: ToolName.CREATE_REPORT,
}


def _now() -> datetime:
    return datetime.now(UTC)


# --- Starting -------------------------------------------------------------------------------------


def start_run(
    db: Session,
    context: OrgContext,
    workflow_type: WorkflowType,
    arguments: Arguments,
    llm: LLMProvider,
) -> "RunView":
    """Store a run and tell a worker about it. What can be checked now is checked now."""
    if arguments.documents:
        try:
            check_documents(db, context, arguments.documents, is_external=llm.is_external)
        except WorkflowError as exc:
            raise _as_http_error(exc.code) from exc
    if llm.is_external and is_ai_budget_used_up(db, context):
        raise _as_http_error(AI_BUDGET_REACHED)
    run = WorkflowRun(
        id=uuid4(),
        organization_id=context.organization_id,
        initiated_by=context.user_id,
        workflow_type=workflow_type,
        provider=llm.name,
        input=arguments.model_dump(mode="json", exclude_none=True),
        due_at=_now() + MESSAGE_GRACE,
    )
    db.add(run)
    record_audit(db, context, "workflow.started", "workflow_run", run.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_workflow_runs_active" not in str(exc.orig):
            raise
        raise _as_http_error("workflow_running") from exc
    send_run(context.organization_id, context.user_id, run.id)
    return get_run(db, context, run.id)


def _as_http_error(code: str) -> AppError:
    if code == AI_BUDGET_REACHED:
        return TooManyRequestsError(code, MESSAGES[code], seconds_until_tomorrow())
    error = NotFoundError if code == "document_not_found" else ConflictError
    return error(code, MESSAGES[code])


def send_run(organization_id: UUID, user_id: UUID, run_id: UUID) -> None:
    """Never fails the request: if Redis is down, the sweep sends the run later."""
    from worker.celery_app import celery_app

    ids = [str(organization_id), str(user_id), str(run_id)]
    try:
        celery_app.send_task(TASK_NAME, args=ids, queue=QUEUE, retry=False)
    except Exception:
        logger.exception("could not queue workflow; the sweep will", extra={"run_id": run_id})


def sweep_runs(max_runs: int = 100) -> int:
    """Send runs again whose message was lost, and mark those of dead workers as failed.

    See migration 0009 for the function. Returns how many were sent again.
    """
    with get_sessionmaker()() as db:
        rows = db.execute(
            text("SELECT organization_id, user_id, run_id FROM app_sweep_workflow_runs(:max_runs)"),
            {"max_runs": max_runs},
        ).all()
        db.commit()
    for organization_id, user_id, run_id in rows:
        logger.info("sending workflow again", extra={"run_id": run_id})
        send_run(organization_id, user_id, run_id)
    return len(rows)


# --- Working --------------------------------------------------------------------------------------


def execute_run(
    organization_id: UUID,
    user_id: UUID,
    run_id: UUID,
    *,
    llm: LLMProvider,
    settings: Settings,
    load_embedder: Callable[[], Embedder],
    limits: Limits = LIMITS,
) -> None:
    """Work on one run. Safe to call any number of times: only the first call does anything."""
    log = {"run_id": run_id, "organization_id": organization_id, "user_id": user_id}
    # Row-level security shows this session only runs of this person in this organization.
    with tenant_session(organization_id, user_id) as db:
        run = _claim(db, organization_id, user_id, run_id)
        if run is None:
            logger.info("workflow already claimed, finished or deleted", extra=log)
            return
        try:
            context = read_context(db, organization_id, user_id)
            if context is None:
                raise WorkflowError("not_a_member")
            if llm.name != run.provider:
                # The page may have said that nothing leaves the server.
                raise WorkflowError("provider_changed")
            execution = Execution(db, run_id, context, llm, settings, load_embedder, limits)
            output = call_tool(execution, WORKFLOWS[run.workflow_type], run.input)
            _finish(db, execution, output)
        except RunLostError:
            logger.warning("workflow was deleted or given up; result discarded", extra=log)
        except WorkflowError as exc:
            logger.info("workflow failed", extra={**log, "error_code": exc.code})
            _fail(db, run_id, exc.code)
        except SoftTimeLimitExceeded:
            logger.error("workflow timed out", extra=log)
            _fail(db, run_id, "time_limit")
        except Exception:
            logger.exception("workflow failed", extra=log)
            _fail(db, run_id, "workflow_failed")
        else:
            logger.info("workflow finished", extra={**log, "workflow_type": run.workflow_type})


def _claim(db: Session, organization_id: UUID, user_id: UUID, run_id: UUID) -> WorkflowRun | None:
    run = db.scalar(
        select(WorkflowRun)
        .where(
            WorkflowRun.organization_id == organization_id,
            WorkflowRun.initiated_by == user_id,
            WorkflowRun.id == run_id,
            WorkflowRun.status == JobStatus.QUEUED,
        )
        .with_for_update()
    )
    if run is None:
        return None
    run.status = JobStatus.RUNNING
    run.started_at = _now()
    run.due_at = _now() + LEASE
    db.commit()
    return run


def _finish(db: Session, execution: Execution, output: Output) -> None:
    db.rollback()
    run = execution.lock_run()
    run.status = JobStatus.SUCCEEDED
    run.output = output.model_dump()
    run.completed_at = _now()
    db.commit()


def _fail(db: Session, run_id: UUID, code: str) -> None:
    db.rollback()
    run = db.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.id == run_id, WorkflowRun.status == JobStatus.RUNNING)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if run is not None:
        run.status = JobStatus.FAILED
        run.error_code = code
        run.completed_at = _now()
    db.commit()


# --- Reading --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunView:
    run: WorkflowRun
    filenames: dict[UUID, str]  # of the documents that still exist
    steps: list[WorkflowStep]
    output: Output | None
    citations: list[Citation]


def _own_runs(context: OrgContext):
    # Explicit filters in addition to RLS, as everywhere: two independent layers.
    return select(WorkflowRun).where(
        WorkflowRun.organization_id == context.organization_id,
        WorkflowRun.initiated_by == context.user_id,
    )


def document_ids(run: WorkflowRun) -> list[UUID]:
    """The documents that the person chose, in their order."""
    ids = run.input.get("document_ids") or [run.input.get("document_id")]
    return [UUID(document_id) for document_id in ids if document_id]


def list_runs(db: Session, context: OrgContext, limit: int) -> list[RunView]:
    """The newest runs of this person, without steps and results."""
    query = _own_runs(context).order_by(WorkflowRun.created_at.desc(), WorkflowRun.id).limit(limit)
    runs = list(db.scalars(query))
    names = find_filenames(db, context, {i for run in runs for i in document_ids(run)})
    return [RunView(run, names, [], None, []) for run in runs]


def _get_own(db: Session, context: OrgContext, run_id: UUID, *, lock: bool = False) -> WorkflowRun:
    query = _own_runs(context).where(WorkflowRun.id == run_id)
    run = db.scalar(query.with_for_update() if lock else query)
    if run is None:
        raise NotFoundError("workflow_run_not_found", "Workflow not found.")
    return run


def get_run(db: Session, context: OrgContext, run_id: UUID) -> RunView:
    run = _get_own(db, context, run_id)
    steps = list(
        db.scalars(
            select(WorkflowStep)
            .where(
                WorkflowStep.organization_id == context.organization_id,
                WorkflowStep.run_id == run.id,
            )
            .order_by(WorkflowStep.position)
        )
    )
    output = Output.model_validate(run.output) if run.output else None
    references = [reference.model_dump() for reference in output.citations] if output else []
    read = citation_reader(db, context, references)
    names = find_filenames(db, context, document_ids(run))
    return RunView(run, names, steps, output, [read(reference) for reference in references])


def delete_run(db: Session, context: OrgContext, run_id: UUID) -> None:
    """Delete a run and its result. If it is still running, its worker stops at the next step."""
    db.delete(_get_own(db, context, run_id, lock=True))
    db.commit()
