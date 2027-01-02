"""What one organization may use: AI requests per day, documents and storage. See ADR 0015.

Storage has a second limit for all organizations together, because they share one disk.

Everything is counted in PostgreSQL, from rows that exist anyway. So this also works while Redis is
down, and the numbers are the same as on the dashboard.

Nothing is locked while counting. Several requests at the same moment can therefore go over a budget
by a few. Being exact would mean that all members of an organization wait for each other.
"""

import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.llm import LLMError, LLMProvider
from app.llm.fake import FakeProvider
from app.models import Document, UsageLog, WorkflowStep
from app.security.dependencies import OrgContext
from app.services.rate_limits import get_rate_limiter

logger = logging.getLogger(__name__)

MEGABYTE = 1024 * 1024
AI_BUDGET_REACHED = "ai_budget_reached"
AI_BUDGET_MESSAGE = (
    "Your organization has used up its AI requests for today. "
    "Please try again after midnight (UTC)."
)


def _today() -> datetime:
    return datetime.combine(datetime.now(UTC).date(), time.min, tzinfo=UTC)


def seconds_until_tomorrow() -> int:
    return int((_today() + timedelta(days=1) - datetime.now(UTC)).total_seconds()) + 1


def is_ai_budget_used_up(db: Session, context: OrgContext, *, unsaved: int = 0) -> bool:
    """Counts what really went to a provider: also requests that failed, but no reused answers.

    `unsaved` are requests of the caller that are not in the database yet.
    """
    chat = select(
        # A second check of an answer is one more request.
        func.count() + func.count(UsageLog.check_ms)
    ).where(
        UsageLog.organization_id == context.organization_id,
        UsageLog.created_at >= _today(),
        UsageLog.provider != FakeProvider.name,
        UsageLog.model_ms.is_not(None),
    )
    workflows = select(func.count()).where(
        WorkflowStep.organization_id == context.organization_id,
        WorkflowStep.created_at >= _today(),
        WorkflowStep.provider != FakeProvider.name,  # nor NULL: steps that asked no model
    )
    used = (db.scalar(chat) or 0) + (db.scalar(workflows) or 0)
    return used + unsaved >= get_settings().ai_requests_per_day


def take_ai_request(
    db: Session, context: OrgContext, llm: LLMProvider, *, unsaved: int = 0
) -> None:
    """Call directly before each request to a model. Raises `LLMError` if there is none left.

    First the budget of the organization, then that of the whole app: all organizations share one
    account at the provider. The test mode sends nothing, so it needs no budget.
    """
    if not llm.is_external:
        return
    if is_ai_budget_used_up(db, context, unsaved=unsaved):
        raise LLMError(AI_BUDGET_REACHED)
    if not get_rate_limiter().ai_request(llm.name):
        # As if the provider had refused it: the backup model may still have some left.
        raise LLMError("model_quota_exceeded")


def check_space_for(db: Session, context: OrgContext, size_bytes: int) -> None:
    """Raise `ConflictError` if there is no room for one more document of this size."""
    settings = get_settings()
    count, used = db.execute(
        select(func.count(), func.coalesce(func.sum(Document.size_bytes), 0)).where(
            Document.organization_id == context.organization_id
        )
    ).one()
    if count >= settings.max_documents_per_organization:
        raise ConflictError(
            "too_many_documents",
            f"An organization can have at most {settings.max_documents_per_organization} "
            "documents. Please delete some first.",
        )
    if used + size_bytes > settings.max_storage_mb_per_organization * MEGABYTE:
        raise ConflictError(
            "storage_full",
            "There is not enough space for this file. The documents of an organization can take up "
            f"at most {settings.max_storage_mb_per_organization} MB. Please delete some first.",
        )
    # Anybody can create organizations, so their own limit does not protect the disk.
    used_by_all = db.scalar(text("SELECT app_stored_bytes()"))
    if used_by_all + size_bytes > settings.max_storage_mb_total * MEGABYTE:
        logger.error(
            "storage of the whole app is full", extra={"limit_mb": settings.max_storage_mb_total}
        )
        raise ConflictError(
            "app_storage_full",
            "The app has no space for more files at the moment. "
            "Please tell the person who runs it.",
        )
