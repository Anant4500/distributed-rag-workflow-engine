"""The numbers of the dashboard, calculated from what the app logs anyway.

Nothing here reads a question, an answer or a name: `usage_logs` and `workflow_steps` contain none.
Each query names the organization, and row-level security limits it again.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import (
    CTE,
    ColumnElement,
    Date,
    Select,
    and_,
    case,
    cast,
    collate,
    func,
    literal,
    not_,
    null,
    select,
    true,
    union_all,
)
from sqlalchemy.orm import Session

from app.llm.fake import FakeProvider
from app.models import (
    CacheResult,
    IngestionJob,
    JobStatus,
    UsageLog,
    UsageOutcome,
    WorkflowStep,
)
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
    found = _run_together(
        db,
        days=_outcomes_per_day(questions, timedelta(minutes=utc_offset_minutes)),
        real_ai=_question_numbers(questions, is_test=False),
        real_ai_failures=_failures(questions, is_test=False),
        test_mode=_question_numbers(questions, is_test=True),
        test_mode_failures=_failures(questions, is_test=True),
    )
    per_day = {
        (date.fromisoformat(row["day"]), row["is_test"]): _outcomes(row) for row in found["days"]
    }
    calendar = [first_day + timedelta(days=n) for n in range(days)]
    return AnalyticsResponse(
        first_day=first_day,
        last_day=last_day,
        real_ai=_question_stats(*found["real_ai"], found["real_ai_failures"]),
        test_mode=_question_stats(*found["test_mode"], found["test_mode_failures"]),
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
    once, however many questions there are. But all of them are sorted for that, which takes longer
    than everything else. So this is calculated only once (`_run_together`), and in the order of the
    plain bytes ("C"), which is twice as fast as the order of a dictionary.
    """
    log = UsageLog
    request = {"partition_by": collate(log.request_id, "C"), "order_by": log.created_at}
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
        .prefix_with("MATERIALIZED")
    )


def _run_together(db: Session, **queries: Select) -> dict[str, list[dict[str, Any]]]:
    """Run several queries as one statement, so that the database calculates what they have in
    common only once. Returns the rows of each, as JSON."""
    columns = []
    for name, query in queries.items():
        rows = query.subquery()
        as_json = func.jsonb_agg(func.to_jsonb(rows.table_valued()))
        columns.append(select(as_json).scalar_subquery().label(name))
    result = db.execute(select(*columns)).mappings().one()
    return {name: rows or [] for name, rows in result.items()}


def _count_outcomes(questions: CTE) -> list[ColumnElement[int]]:
    outcome = questions.c.outcome
    not_found = (UsageOutcome.NO_EVIDENCE, UsageOutcome.UNSUPPORTED)
    return [
        func.count().filter(outcome == UsageOutcome.ANSWERED).label("answered"),
        func.count().filter(outcome.in_(not_found)).label("not_found"),
        func.count().filter(outcome == UsageOutcome.ERROR).label("failed"),
    ]


def _outcomes(row: dict[str, Any]) -> Outcomes:
    return Outcomes(answered=row["answered"], not_found=row["not_found"], failed=row["failed"])


def _outcomes_per_day(questions: CTE, utc_offset: timedelta) -> Select:
    # Added, and not given as a time zone: PostgreSQL refuses negative ones, as west of London.
    day = cast(func.timezone("UTC", questions.c.created_at) + utc_offset, Date).label("day")
    return select(day, questions.c.is_test, *_count_outcomes(questions)).group_by(
        day, questions.c.is_test
    )


def _failures(questions: CTE, *, is_test: bool) -> Select:
    q = questions.c
    return _count_reasons(q.error_code, q.outcome == UsageOutcome.ERROR, q.is_test == is_test)


def _question_numbers(questions: CTE, *, is_test: bool) -> Select:
    """Always one row, also without any question."""
    q = questions.c
    succeeded = q.outcome != UsageOutcome.ERROR
    # After a first try that failed, a model was asked even if the backup found a saved answer.
    is_new = and_(succeeded, q.asked_model | q.by_backup)
    is_reused = and_(q.cache_result.in_(REUSED), not_(q.by_backup))
    return select(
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


def _question_stats(row: dict[str, Any], failures: list[dict[str, Any]]) -> QuestionStats:
    return QuestionStats(
        questions=row["questions"],
        outcomes=_outcomes(row),
        failures=[Reason(**failure) for failure in failures],
        new_answers=Times(
            count=row["new"],
            median_ms=_rounded(row["new_median"]),
            p95_ms=_rounded(row["new_p95"]),
        ),
        reused_answers=Times(
            count=row["reused"],
            median_ms=_rounded(row["reused_median"]),
            p95_ms=_rounded(row["reused_p95"]),
        ),
        reuse=Reuse(
            looked_up=row["cache_exact"] + row["cache_semantic"] + row["cache_miss"],
            exact=row["cache_exact"],
            semantic=row["cache_semantic"],
            unavailable=row["cache_error"],
        ),
        backup=Backup(questions=row["by_backup"], answered=row["answered_by_backup"]),
    )


# --- Models ---------------------------------------------------------------------------------------


def _model_stats(db: Session, context: OrgContext, since: datetime) -> list[ModelStats]:
    """Every request that really went to a provider, so first tries that failed count here."""
    log, step = UsageLog, WorkflowStep
    from_chat = and_(
        log.organization_id == context.organization_id,
        log.created_at >= since,
        log.provider != FakeProvider.name,
        log.model_ms.is_not(None),
    )
    # One row per request. A second check is one as well; its cost is part of the answer's.
    requests = union_all(
        select(
            log.provider,
            log.model,
            (log.outcome == UsageOutcome.ERROR).label("failed"),
            log.prompt_tokens,
            log.completion_tokens,
            log.estimated_cost_usd,
            true().label("has_cost"),
        ).where(from_chat),
        select(
            log.provider,
            log.model,
            literal(False),
            log.check_prompt_tokens,
            log.check_completion_tokens,
            null(),
            literal(False),
        ).where(from_chat, log.check_ms.is_not(None)),
        select(
            step.provider,
            step.model,
            step.status == JobStatus.FAILED,
            step.prompt_tokens,
            step.completion_tokens,
            step.estimated_cost_usd,
            true(),
        ).where(
            step.organization_id == context.organization_id,
            step.created_at >= since,
            step.provider != FakeProvider.name,  # nor NULL: steps that asked no model
        ),
    ).subquery()
    r = requests.c
    rows = db.execute(
        select(
            r.provider,
            r.model,
            func.count().label("requests"),
            func.count().filter(r.failed).label("failed"),
            # NULL if no request reported a number: a sum of nothing must not look like zero.
            func.sum(r.prompt_tokens).label("prompt_tokens"),
            func.sum(r.completion_tokens).label("completion_tokens"),
            func.count()
            .filter(r.prompt_tokens.is_(None) | r.completion_tokens.is_(None))
            .label("requests_without_tokens"),
            func.sum(r.estimated_cost_usd).label("estimated_cost_usd"),
            func.count()
            .filter(r.has_cost, r.estimated_cost_usd.is_(None))
            .label("answers_without_cost"),
        )
        .group_by(r.provider, r.model)
        .order_by(func.count().desc(), r.provider, r.model)
    )
    return [ModelStats.model_validate(dict(row)) for row in rows.mappings()]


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
        failures=[
            Reason(code=reason.code, count=reason.count)
            for reason in db.execute(
                _count_reasons(job.error_code, job.status == JobStatus.FAILED, in_period)
            )
        ],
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


def _count_reasons(code, *conditions) -> Select:
    """The most frequent first."""
    return (
        select(func.coalesce(code, "unknown").label("code"), func.count().label("count"))
        .where(*conditions)
        .group_by(code)
        .order_by(func.count().desc(), code)
    )


def _rounded(value: float | None) -> int | None:
    return None if value is None else round(value)


def _seconds(value: float | None) -> float | None:
    # Two clocks are compared (the database's and the worker's), so tiny negative times can occur.
    return None if value is None else max(round(float(value), 1), 0.0)
