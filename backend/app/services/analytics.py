"""The numbers of the dashboard, calculated from what the app logs anyway.

Nothing here reads a question, an answer or a name: `usage_logs` contains none. Each query names the
organization, and row-level security limits it again.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone

from sqlalchemy import CTE, ColumnElement, Date, and_, case, cast, func, not_, select, true
from sqlalchemy.orm import Session

from app.llm.fake import FakeProvider
from app.models import CacheResult, IngestionJob, JobStatus, UsageLog, UsageOutcome
from app.schemas.analytics import (
    AnalyticsResponse,
    Backup,
    Day,
    ModelStats,
    Outcomes,
    ProcessingStats,
    QuestionStats,
    Reason,
    Reuse,
    Times,
)
from app.security.dependencies import OrgContext

# Both rows of one question are written within this time. A caller can choose the request ID, so
# without a limit an old error could be mistaken for the first try of a much later question.
SAME_QUESTION = timedelta(minutes=5)
REUSED = (CacheResult.EXACT, CacheResult.SEMANTIC)


def read_analytics(
    db: Session,
    context: OrgContext,
    *,
    days: int,
    utc_offset_minutes: int,
    now: datetime | None = None,
) -> AnalyticsResponse:
    """The last `days` calendar days, today included, as the clock of the reader shows them."""
    clock = timezone(timedelta(minutes=utc_offset_minutes))
    last_day = (now or datetime.now(UTC)).astimezone(clock).date()
    first_day = last_day - timedelta(days=days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=clock)

    questions = _questions(context, since)
    per_day = _outcomes_per_day(db, questions, timedelta(minutes=utc_offset_minutes))
    calendar = [first_day + timedelta(days=n) for n in range(days)]
    return AnalyticsResponse(
        first_day=first_day,
        last_day=last_day,
        real_ai=_question_stats(db, questions, is_test=False),
        test_mode=_question_stats(db, questions, is_test=True),
        days=[
            Day(
                day=day,
                real_ai=per_day.get((day, False), Outcomes()),
                test_mode=per_day.get((day, True), Outcomes()),
            )
            for day in calendar
        ],
        models=_model_stats(db, context, since),
        processing=_processing_stats(db, context, since),
    )


# --- Questions ------------------------------------------------------------------------------------


def _questions(context: OrgContext, since: datetime) -> CTE:
    """One row per question, with what the user got in the end.

    If the backup took over, `usage_logs` has two rows with the same request ID. The first try is
    left out here, because the user never saw that error, but the time it took is added: the user
    did wait for it.

    `lead` and `lag` look at the next and the previous row of the same request. So the table is read
    once, however many questions there are.
    """
    log = UsageLog
    request = {"partition_by": log.request_id, "order_by": log.created_at}
    first_try_ms = log.retrieval_ms + func.coalesce(log.model_ms, 0)
    rows = (
        select(
            log.created_at,
            log.outcome,
            log.error_code,
            log.cache_result,
            log.model_ms,
            log.fallback_from,
            (log.provider == FakeProvider.name).label("is_test"),
            (first_try_ms + func.coalesce(log.check_ms, 0)).label("own_ms"),
            and_(
                log.outcome == UsageOutcome.ERROR,
                func.lead(log.fallback_from).over(**request) == log.model,
                func.lead(log.created_at).over(**request) <= log.created_at + SAME_QUESTION,
            ).label("backup_took_over"),
            case(
                (
                    and_(
                        func.lag(log.model).over(**request) == log.fallback_from,
                        func.lag(log.created_at).over(**request) >= log.created_at - SAME_QUESTION,
                    ),
                    func.lag(first_try_ms).over(**request),
                ),
                else_=0,
            ).label("first_try_ms"),
        )
        .where(log.organization_id == context.organization_id, log.created_at >= since)
        .subquery()
    )
    return (
        select(
            rows.c.created_at,
            rows.c.outcome,
            rows.c.error_code,
            rows.c.cache_result,
            rows.c.is_test,
            rows.c.fallback_from.is_not(None).label("by_backup"),
            rows.c.model_ms.is_not(None).label("asked_model"),
            (rows.c.own_ms + rows.c.first_try_ms).label("total_ms"),
        )
        # "is not true", because a comparison with a missing next row is neither true nor false.
        .where(rows.c.backup_took_over.is_not(true()))
        .cte("questions")
    )


def _count_outcomes(questions: CTE) -> list[ColumnElement[int]]:
    outcome = questions.c.outcome
    not_found = (UsageOutcome.NO_EVIDENCE, UsageOutcome.UNSUPPORTED)
    return [
        func.count().filter(outcome == UsageOutcome.ANSWERED).label("answered"),
        func.count().filter(outcome.in_(not_found)).label("not_found"),
        func.count().filter(outcome == UsageOutcome.ERROR).label("failed"),
    ]


def _outcomes_per_day(
    db: Session, questions: CTE, utc_offset: timedelta
) -> dict[tuple[date, bool], Outcomes]:
    day = cast(func.timezone(utc_offset, questions.c.created_at), Date)
    rows = db.execute(
        select(day, questions.c.is_test, *_count_outcomes(questions)).group_by(
            day, questions.c.is_test
        )
    )
    return {
        (row[0], row[1]): Outcomes(
            answered=row.answered, not_found=row.not_found, failed=row.failed
        )
        for row in rows
    }


def _question_stats(db: Session, questions: CTE, *, is_test: bool) -> QuestionStats:
    q = questions.c
    succeeded = q.outcome != UsageOutcome.ERROR
    # After a first try that failed, a model was asked even if the backup found a saved answer.
    is_new = and_(succeeded, q.asked_model | q.by_backup)
    is_reused = and_(q.cache_result.in_(REUSED), not_(q.by_backup))
    row = db.execute(
        select(
            func.count().label("questions"),
            *_count_outcomes(questions),
            func.count().filter(is_new).label("new"),
            _median(q.total_ms, is_new).label("new_median"),
            _p95(q.total_ms, is_new).label("new_p95"),
            func.count().filter(is_reused).label("reused"),
            _median(q.total_ms, is_reused).label("reused_median"),
            _p95(q.total_ms, is_reused).label("reused_p95"),
            *(
                func.count().filter(q.cache_result == result).label(f"cache_{result}")
                for result in CacheResult
            ),
            func.count().filter(q.by_backup).label("by_backup"),
            func.count()
            .filter(q.by_backup, q.outcome == UsageOutcome.ANSWERED)
            .label("answered_by_backup"),
        ).where(q.is_test == is_test)
    ).one()
    return QuestionStats(
        questions=row.questions,
        outcomes=Outcomes(answered=row.answered, not_found=row.not_found, failed=row.failed),
        failures=_reasons(db, q.error_code, q.outcome == UsageOutcome.ERROR, q.is_test == is_test),
        new_answers=Times(
            count=row.new, median_ms=_rounded(row.new_median), p95_ms=_rounded(row.new_p95)
        ),
        reused_answers=Times(
            count=row.reused,
            median_ms=_rounded(row.reused_median),
            p95_ms=_rounded(row.reused_p95),
        ),
        reuse=Reuse(
            looked_up=row.cache_exact + row.cache_semantic + row.cache_miss,
            exact=row.cache_exact,
            semantic=row.cache_semantic,
            unavailable=row.cache_error,
        ),
        backup=Backup(questions=row.by_backup, answered=row.answered_by_backup),
    )


# --- Models ---------------------------------------------------------------------------------------


def _model_stats(db: Session, context: OrgContext, since: datetime) -> list[ModelStats]:
    """Every request that really went to a provider, so first tries that failed count here."""
    log = UsageLog
    asked, checked = log.model_ms.is_not(None), log.check_ms.is_not(None)
    no_tokens = log.prompt_tokens.is_(None) | log.completion_tokens.is_(None)
    no_check_tokens = log.check_prompt_tokens.is_(None) | log.check_completion_tokens.is_(None)
    rows = db.execute(
        select(
            log.provider,
            log.model,
            (func.count() + func.count().filter(checked)).label("requests"),
            func.count().filter(log.outcome == UsageOutcome.ERROR).label("failed"),
            _sum_of_both(log.prompt_tokens, log.check_prompt_tokens).label("prompt_tokens"),
            _sum_of_both(log.completion_tokens, log.check_completion_tokens).label(
                "completion_tokens"
            ),
            (func.count().filter(no_tokens) + func.count().filter(checked, no_check_tokens)).label(
                "requests_without_tokens"
            ),
            func.sum(log.estimated_cost_usd).label("estimated_cost_usd"),
            func.count().filter(log.estimated_cost_usd.is_(None)).label("answers_without_cost"),
        )
        .where(
            log.organization_id == context.organization_id,
            log.created_at >= since,
            log.provider != FakeProvider.name,
            asked,
        )
        .group_by(log.provider, log.model)
        .order_by(func.count().desc(), log.provider, log.model)
    )
    return [ModelStats.model_validate(dict(row)) for row in rows.mappings()]


def _sum_of_both(answers, checks) -> ColumnElement[int | None]:
    """NULL only if no request reported a number: a sum of nothing must not look like zero."""
    known = func.count(answers) + func.count(checks) > 0
    return case(
        (known, func.coalesce(func.sum(answers), 0) + func.coalesce(func.sum(checks), 0)),
        else_=None,
    )


# --- Documents ------------------------------------------------------------------------------------


def _processing_stats(db: Session, context: OrgContext, since: datetime) -> ProcessingStats:
    job = IngestionJob
    succeeded = job.status == JobStatus.SUCCEEDED
    in_period = and_(job.organization_id == context.organization_id, job.created_at >= since)
    seconds = func.extract("epoch", job.completed_at - job.created_at)
    row = db.execute(
        select(
            func.count().filter(succeeded).label("succeeded"),
            func.count().filter(job.status == JobStatus.FAILED).label("failed"),
            func.count()
            .filter(job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)))
            .label("unfinished"),
            _median(seconds, succeeded).label("median"),
            _p95(seconds, succeeded).label("p95"),
        ).where(in_period)
    ).one()
    return ProcessingStats(
        succeeded=row.succeeded,
        failed=row.failed,
        unfinished=row.unfinished,
        failures=_reasons(db, job.error_code, job.status == JobStatus.FAILED, in_period),
        median_seconds=_seconds(row.median),
        p95_seconds=_seconds(row.p95),
    )


# --- Helpers --------------------------------------------------------------------------------------


def _median(value, condition) -> ColumnElement[float | None]:
    # NULLs are ignored, so rows that do not match the condition do not take part.
    return func.percentile_cont(0.5).within_group(case((condition, value), else_=None))


def _p95(value, condition) -> ColumnElement[float | None]:
    # "disc" returns a time that really occurred. "cont" would estimate one between two rows, and
    # with few rows fewer than 95 percent would be as fast as that.
    return func.percentile_disc(0.95).within_group(case((condition, value), else_=None))


def _reasons(db: Session, code, *conditions) -> list[Reason]:
    rows = db.execute(
        select(func.coalesce(code, "unknown"), func.count())
        .where(*conditions)
        .group_by(code)
        .order_by(func.count().desc(), code)
    )
    return [Reason(code=name, count=count) for name, count in rows]


def _rounded(value: float | None) -> int | None:
    return None if value is None else round(value)


def _seconds(value: float | None) -> float | None:
    # Two clocks are compared (the database's and the worker's), so tiny negative times can occur.
    return None if value is None else max(round(float(value), 1), 0.0)
