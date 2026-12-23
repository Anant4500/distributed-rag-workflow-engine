"""What every step of a run has to pass: permission, consent, limits and the log.

The tools get an `Execution` and nothing else. It is their only way to a model, and each step they
take leaves a row in `workflow_steps`.
"""

import logging
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.llm import LLMError, LLMProvider, LLMRequest, estimate_cost
from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    JobStatus,
    Membership,
    MembershipStatus,
    StepAction,
    ToolName,
    User,
    WorkflowRun,
    WorkflowStep,
)
from app.security.dependencies import OrgContext
from app.services.budgets import take_ai_request
from app.services.embeddings import Embedder
from app.services.grounding import CitationError, ConsentError
from app.services.retrieval import RetrievedChunk, drop_revoked
from app.workflows.errors import RunLostError, WorkflowError
from app.workflows.limits import LIMITS, Limits

logger = logging.getLogger(__name__)

# A worker that is silent for this long is considered dead. It says that it is alive at the start of
# each step, and a step has at most one AI request, which takes at most two minutes.
LEASE = timedelta(minutes=4)
CHARACTERS_PER_TOKEN = 3  # a careful guess, used only until the provider reports the real number


def check_documents(
    db: Session,
    context: OrgContext,
    document_ids: Iterable[UUID],
    *,
    is_external: bool,
    limits: Limits | None = LIMITS,
) -> None:
    """Raise `WorkflowError` unless this person may use all these documents for this, right now.

    `limits` is None if they are not read completely, so that their size does not matter.
    """
    rows = db.execute(
        select(
            Document.id,
            Document.status,
            Document.external_ai_allowed,
            func.count(DocumentChunk.id).label("passages"),
            func.coalesce(func.sum(func.length(DocumentChunk.content)), 0).label("characters"),
        )
        .outerjoin(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(
            Document.organization_id == context.organization_id,
            Document.id.in_(set(document_ids)),
        )
        .group_by(Document.id)
    )
    found = {row.id: row for row in rows}
    if not found.keys() >= set(document_ids):
        raise WorkflowError("document_not_found")
    if any(row.status != DocumentStatus.READY or not row.passages for row in found.values()):
        raise WorkflowError("document_not_ready")
    if is_external and not all(row.external_ai_allowed for row in found.values()):
        raise WorkflowError("external_ai_not_allowed")
    if limits and (
        sum(row.characters for row in found.values()) > limits.characters
        or sum(row.passages for row in found.values()) > limits.passages
    ):
        raise WorkflowError("documents_too_long")


@dataclass
class StepLog:
    """What is known about a step so far. Stored when the step ends, however it ends."""

    id: UUID
    details: dict
    provider: str | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    estimated_cost_usd: Decimal | None = None


@dataclass
class Execution:
    """One run while a worker works on it."""

    db: Session
    run_id: UUID
    context: OrgContext
    llm: LLMProvider
    settings: Settings
    load_embedder: Callable[[], Embedder]
    limits: Limits = LIMITS
    _started: float = field(default_factory=time.monotonic)
    _steps: int = 0
    _requests: int = 0
    _tokens: int = 0

    @property
    def is_external(self) -> bool:
        return self.llm.is_external

    @property
    def _seconds_left(self) -> float:
        return self._started + self.limits.seconds - time.monotonic()

    # --- Permission -------------------------------------------------------------------------------

    def lock_run(self) -> WorkflowRun:
        """The run's row, locked until the end of the transaction. Raises if it is no longer ours.

        A run is claimed only once, so if it is still running, it is this worker that runs it.
        """
        run = self.db.scalar(
            select(WorkflowRun)
            .where(
                WorkflowRun.organization_id == self.context.organization_id,
                WorkflowRun.initiated_by == self.context.user_id,
                WorkflowRun.id == self.run_id,
                WorkflowRun.status == JobStatus.RUNNING,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if run is None:
            raise RunLostError
        return run

    def _check_member(self) -> None:
        """Somebody can be removed from the organization while their workflow is running."""
        if read_context(self.db, self.context.organization_id, self.context.user_id) is None:
            raise WorkflowError("not_a_member")

    def check_documents(self, document_ids: Iterable[UUID], *, whole: bool = True) -> None:
        """`whole` if they are going to be read completely. Then they may not be too long."""
        check_documents(
            self.db,
            self.context,
            document_ids,
            is_external=self.is_external,
            limits=self.limits if whole else None,
        )

    def remember_search(self, query: str) -> int:
        """Store the words of a search with the run, and return its number for the log.

        The run is private to the person who started it. The log is not, so it gets no words.
        """
        self.db.commit()
        run = self.lock_run()
        searches = [*(run.searches or []), query]
        if len(searches) > self.limits.searches:
            raise WorkflowError("step_limit")
        run.searches = searches
        self.db.commit()
        return len(searches)

    # --- Steps ------------------------------------------------------------------------------------

    @contextmanager
    def step(self, tool: ToolName, action: StepAction, **details) -> Iterator[StepLog]:
        """Log everything inside the `with` block as one step. `details` are numbers and IDs."""
        log = self._begin(tool, action, details)
        started = time.perf_counter()
        error_code: str | None = "workflow_failed"
        try:
            yield log
            error_code = None
        except WorkflowError as exc:
            error_code = exc.code
            raise
        except CitationError:
            # "from None": the rejected text must not get into a log through this error.
            error_code = "model_unverified"
            raise WorkflowError(error_code) from None
        except SoftTimeLimitExceeded:
            error_code = "time_limit"
            raise
        finally:
            self._end(log, tool, action, error_code, started)

    def _begin(self, tool: ToolName, action: StepAction, details: dict) -> StepLog:
        if self._steps >= self.limits.steps:
            raise WorkflowError("step_limit")
        if self._seconds_left <= 0:
            raise WorkflowError("time_limit")
        self.db.commit()  # a new transaction sees every change committed until now
        run = self.lock_run()
        self._check_member()
        run.due_at = datetime.now(UTC) + LEASE
        self._steps += 1
        log = StepLog(id=uuid4(), details=details)
        self.db.add(
            WorkflowStep(
                id=log.id,
                organization_id=self.context.organization_id,
                user_id=self.context.user_id,
                run_id=self.run_id,
                position=self._steps,
                tool=tool,
                action=action,
                details=details,
            )
        )
        self.db.commit()
        return log

    def _end(
        self,
        log: StepLog,
        tool: ToolName,
        action: StepAction,
        error_code: str | None,
        started: float,
    ) -> None:
        duration_ms = round((time.perf_counter() - started) * 1000)
        status = JobStatus.FAILED if error_code else JobStatus.SUCCEEDED
        self.db.rollback()  # nothing is left open except after an error
        # By ID, whatever has happened to the run: if it was deleted, the request still counts.
        self.db.execute(
            update(WorkflowStep)
            .where(
                WorkflowStep.organization_id == self.context.organization_id,
                WorkflowStep.id == log.id,
            )
            .values(
                status=status,
                error_code=error_code,
                details=log.details,
                provider=log.provider,
                model=log.model,
                prompt_tokens=log.prompt_tokens,
                completion_tokens=log.completion_tokens,
                estimated_cost_usd=log.estimated_cost_usd,
                duration_ms=duration_ms,
            )
        )
        self.db.commit()
        logger.info(
            "workflow step finished",
            extra={
                "run_id": self.run_id,
                "organization_id": self.context.organization_id,
                "user_id": self.context.user_id,
                "tool": tool,
                "action": action,
                "status": status,
                "error_code": error_code,
                "duration_ms": duration_ms,
                "provider": log.provider,
                "model": log.model,
            },
        )

    # --- The model --------------------------------------------------------------------------------

    def ask(self, log: StepLog, request: LLMRequest, chunks: list[RetrievedChunk]) -> str:
        """Send one request. `chunks` are the passages that its text comes from.

        Nothing is repeated and no other model is tried: requests are limited, and the person who
        started the workflow can start it again.
        """
        characters = len(request.system) + len(request.user)
        expected = characters // CHARACTERS_PER_TOKEN + request.max_output_tokens
        if self._requests >= self.limits.requests:
            raise WorkflowError("request_limit")
        if self._tokens + expected > self.limits.tokens:
            raise WorkflowError("token_limit")
        try:
            take_ai_request(self.db, self.context, self.llm)
        except LLMError as exc:
            raise WorkflowError(exc.code) from exc

        self._check_consent(chunks)
        log.provider, log.model = self.llm.name, self.llm.model
        self.db.execute(
            update(WorkflowStep)
            .where(
                WorkflowStep.organization_id == self.context.organization_id,
                WorkflowStep.id == log.id,
            )
            .values(provider=log.provider, model=log.model)
        )
        # Ends the transaction too: no lock is held while the model is working.
        self.db.commit()

        self._requests += 1
        seconds = max(self._seconds_left, 0.1)
        try:
            response = self.llm.generate(replace(request, timeout_seconds=seconds))
        except LLMError as exc:
            self._tokens += expected
            raise WorkflowError(exc.code) from exc
        log.prompt_tokens = response.input_tokens
        log.completion_tokens = response.output_tokens
        log.estimated_cost_usd = estimate_cost(response, self.settings, self.llm.name)
        if response.input_tokens is None or response.output_tokens is None:
            self._tokens += expected
        else:
            self._tokens += response.input_tokens + response.output_tokens
        return response.text

    def _check_consent(self, chunks: list[RetrievedChunk]) -> None:
        """Directly before each request. Two checks, so that one mistake cannot disable both."""
        if self.is_external and not all(chunk.external_ai_allowed for chunk in chunks):
            raise ConsentError  # they should never have been read for this purpose
        self.db.commit()  # a new transaction sees every change committed until now
        if chunks:
            self.check_documents({chunk.document_id for chunk in chunks}, whole=False)
        if self.is_external and len(drop_revoked(self.db, self.context, chunks)) != len(chunks):
            raise WorkflowError("external_ai_not_allowed")


def read_context(db: Session, organization_id: UUID, user_id: UUID) -> OrgContext | None:
    """The membership of the person who started a run, or None if they may do nothing here."""
    role = db.scalar(
        select(Membership.role)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.organization_id == organization_id,
            Membership.user_id == user_id,
            Membership.status == MembershipStatus.ACTIVE,
            User.is_active.is_(True),
        )
    )
    return OrgContext(organization_id, user_id, role) if role else None
