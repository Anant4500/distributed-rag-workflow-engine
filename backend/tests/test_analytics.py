"""The numbers of the dashboard. Every expected value was worked out by hand from the rows."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.db.session import get_engine, tenant_session
from app.models import Document, IngestionJob, JobStatus, Role, UsageLog, WorkflowStep
from app.security.dependencies import OrgContext
from app.services.analytics import read_analytics

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
NOTHING = {"answered": 0, "not_found": 0, "failed": 0}


@pytest.fixture
def add(owner_engine):
    """Write rows as the app would have written them."""

    def write(*rows) -> None:
        with Session(owner_engine) as db:
            db.add_all(rows)
            db.commit()

    return write


def _asked(org: str, **changes) -> UsageLog:
    """A question that a real model answered in 100 + 900 ms."""
    row = {
        "organization_id": UUID(org),
        "request_id": str(uuid4()),
        "outcome": "answered",
        "provider": "gemini",
        "model": "flash",
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "retrieval_ms": 100,
        "model_ms": 900,
        "retrieved": [],
        "created_at": NOW,
    }
    return UsageLog(**row | changes)


def _not_asked(org: str, **changes) -> UsageLog:
    """No model was needed, so nothing is known about tokens."""
    nothing = {"model_ms": None, "prompt_tokens": None, "completion_tokens": None}
    return _asked(org, **nothing | changes)


def _read(org: str, *, days: int = 7, offset: int = 0, tenant: str | None = None, now=NOW) -> dict:
    context = OrgContext(organization_id=UUID(org), user_id=uuid4(), role=Role.OWNER)
    with tenant_session(UUID(tenant or org)) as db:
        stats = read_analytics(db, context, days=days, utc_offset_minutes=offset, now=now)
    return stats.model_dump()


# --- Questions ------------------------------------------------------------------------------------


def test_outcomes_and_reasons(tenants, add) -> None:
    org = tenants.org_a
    add(
        _asked(org),
        _asked(org),
        _asked(org, outcome="unsupported"),
        _not_asked(org, outcome="no_evidence"),
        _asked(org, outcome="error", error_code="model_timeout", prompt_tokens=None),
        _asked(org, outcome="error", error_code="model_unverified"),
        _asked(org, outcome="error", error_code="model_timeout", prompt_tokens=None),
    )
    stats = _read(org)["real_ai"]
    assert stats["questions"] == 7
    assert stats["outcomes"] == {"answered": 2, "not_found": 2, "failed": 3}
    assert stats["failures"] == [
        {"code": "model_timeout", "count": 2},
        {"code": "model_unverified", "count": 1},
    ]


def test_times(tenants, add) -> None:
    """Totals: 200, 300, ..., 2100 ms. The middle is 1150, and 19 of 20 took at most 2000."""
    org = tenants.org_a
    add(
        *(_asked(org, model_ms=n * 100) for n in range(1, 21)),
        _asked(org, outcome="error", error_code="model_timeout", model_ms=45_000),
        _not_asked(org, outcome="no_evidence", retrieval_ms=9000),
        _not_asked(org, cache_result="exact", retrieval_ms=20),
        _not_asked(org, cache_result="semantic", retrieval_ms=30),
    )
    stats = _read(org)["real_ai"]
    # Errors and questions without a model would only blur how fast an answer is.
    assert stats["new_answers"] == {"count": 20, "median_ms": 1150, "p95_ms": 2000}
    assert stats["reused_answers"] == {"count": 2, "median_ms": 25, "p95_ms": 30}


def test_reuse(tenants, add) -> None:
    org = tenants.org_a
    add(
        _asked(org),  # the cache was off
        _asked(org, cache_result="miss"),
        _asked(org, cache_result="miss"),
        _asked(org, cache_result="error"),  # Redis was down
        _not_asked(org, cache_result="exact"),
        _not_asked(org, cache_result="exact"),
        _not_asked(org, cache_result="semantic"),
    )
    assert _read(org)["real_ai"]["reuse"] == {
        "looked_up": 5,
        "exact": 2,
        "semantic": 1,
        "unavailable": 1,
    }


def test_test_mode_is_kept_apart(tenants, add) -> None:
    org = tenants.org_a
    quote = {"provider": "fake", "model": "quote", "model_ms": 0, "retrieval_ms": 30}
    add(
        _asked(org),
        _asked(org, **quote, prompt_tokens=None, completion_tokens=None),
        _not_asked(org, **quote | {"model_ms": None}, outcome="no_evidence"),
    )
    stats = _read(org)
    assert (stats["real_ai"]["questions"], stats["test_mode"]["questions"]) == (1, 2)
    assert stats["real_ai"]["new_answers"]["median_ms"] == 1000
    assert stats["test_mode"]["new_answers"] == {"count": 1, "median_ms": 30, "p95_ms": 30}
    assert [model["provider"] for model in stats["models"]] == ["gemini"]
    assert stats["days"][-1]["real_ai"] == NOTHING | {"answered": 1}
    assert stats["days"][-1]["test_mode"] == NOTHING | {"answered": 1, "not_found": 1}


def test_nothing_is_unknown_and_not_zero(tenants) -> None:
    stats = _read(tenants.org_a)
    for part in (stats["real_ai"], stats["test_mode"]):
        assert part["questions"] == 0
        assert part["new_answers"] == {"count": 0, "median_ms": None, "p95_ms": None}
    assert stats["models"] == []
    assert stats["processing"]["median_seconds"] is None
    assert [day["real_ai"] for day in stats["days"]] == [NOTHING] * 7


# --- Two tries for one question -------------------------------------------------------------------


def _first_try(org: str, **changes) -> UsageLog:
    failed = {"outcome": "error", "error_code": "model_quota_exceeded", "prompt_tokens": None}
    failed |= {"completion_tokens": None, "model_ms": 2000, "request_id": "one"}
    return _asked(org, **failed | changes)


def _backup(org: str, **changes) -> UsageLog:
    second = {"provider": "groq", "model": "oss", "fallback_from": "flash", "request_id": "one"}
    return _asked(org, **second | {"created_at": NOW + timedelta(seconds=3)} | changes)


def test_the_backup_belongs_to_the_same_question(tenants, add) -> None:
    org = tenants.org_a
    add(_first_try(org), _backup(org))
    stats = _read(org)
    real = stats["real_ai"]
    assert (real["questions"], real["outcomes"]) == (1, NOTHING | {"answered": 1})
    assert real["failures"] == []
    assert real["backup"] == {"questions": 1, "answered": 1}
    assert real["new_answers"]["median_ms"] == 100 + 2000 + 100 + 900  # the user waited for both
    assert [(m["model"], m["requests"], m["failed"]) for m in stats["models"]] == [
        ("flash", 1, 1),
        ("oss", 1, 0),
    ]


def test_both_models_failed(tenants, add) -> None:
    org = tenants.org_a
    add(_first_try(org), _backup(org, outcome="error", error_code="model_timeout"))
    real = _read(org)["real_ai"]
    assert (real["questions"], real["outcomes"]) == (1, NOTHING | {"failed": 1})
    assert real["failures"] == [{"code": "model_timeout", "count": 1}]
    assert real["backup"] == {"questions": 1, "answered": 0}


def test_a_saved_answer_of_the_backup_is_not_called_quick(tenants, add) -> None:
    org = tenants.org_a
    saved = {"model_ms": None, "prompt_tokens": None, "completion_tokens": None}
    add(_first_try(org), _backup(org, **saved, cache_result="exact"))
    real = _read(org)["real_ai"]
    assert real["reuse"]["exact"] == 1
    assert real["reused_answers"]["count"] == 0
    assert real["new_answers"]["median_ms"] == 100 + 2000 + 100


def test_two_tries_around_midnight(tenants, add) -> None:
    """No day may show a failure that nobody saw, or a negative number."""
    org = tenants.org_a
    midnight = datetime(2026, 12, 23, tzinfo=UTC)
    add(
        _first_try(org, created_at=midnight - timedelta(seconds=1)),
        _backup(org, created_at=midnight + timedelta(seconds=1)),
    )
    yesterday, today = _read(org)["days"][-2:]
    assert (yesterday["real_ai"], today["real_ai"]) == (NOTHING, NOTHING | {"answered": 1})


def test_a_request_id_can_be_used_again(tenants, add) -> None:
    """The caller may choose it, so the same one does not always mean the same question."""
    org = tenants.org_a
    add(
        _first_try(org, created_at=NOW - timedelta(hours=1)),  # nobody helped here
        _backup(org),
        _asked(org, request_id="one", created_at=NOW + timedelta(seconds=9)),
    )
    real = _read(org)["real_ai"]
    assert real["outcomes"] == {"answered": 2, "not_found": 0, "failed": 1}
    assert real["new_answers"]["median_ms"] == 1000  # nobody waited for that first try


# --- Days -----------------------------------------------------------------------------------------


def test_days_follow_the_clock_of_the_reader(tenants, add) -> None:
    """20:00 in London is already 01:30 on the next day in India."""
    org = tenants.org_a
    add(_asked(org, created_at=datetime(2026, 12, 22, 20, 0, tzinfo=UTC)))

    def day_of_question(offset: int) -> list[date]:
        days = _read(org, offset=offset)["days"]
        return [day["day"] for day in days if day["real_ai"]["answered"]]

    assert day_of_question(0) == [date(2026, 12, 22)]
    assert day_of_question(330) == [date(2026, 12, 23)]


@pytest.mark.parametrize(
    ("offset", "day"), [(-60, 22), (-300, 22), (-480, 22), (-840, 22), (0, 23), (840, 23)]
)
def test_days_west_of_london(tenants, add, offset, day) -> None:
    """Half past midnight in London is still the day before in America."""
    add(_asked(tenants.org_a, created_at=datetime(2026, 12, 23, 0, 30, tzinfo=UTC)))
    days = _read(tenants.org_a, offset=offset)["days"]
    assert [d["day"] for d in days if d["real_ai"]["answered"]] == [date(2026, 12, day)]


def test_all_questions_are_sorted_only_once(tenants, busy) -> None:
    """That takes longer than everything else, so each number must not do it again."""
    statements = []

    def remember(_connection, _cursor, statement, *_) -> None:
        statements.append(statement)

    event.listen(get_engine(), "before_cursor_execute", remember)
    try:
        _read(tenants.org_a, now=datetime.now(UTC))
    finally:
        event.remove(get_engine(), "before_cursor_execute", remember)
    sorting = [statement for statement in statements if "PARTITION BY" in statement]
    assert len(sorting) == 1
    assert "questions AS MATERIALIZED" in sorting[0]


def test_the_period(tenants, add) -> None:
    """Seven days: today and the six before, from their first moment on."""
    org = tenants.org_a
    start = datetime(2026, 12, 17, tzinfo=UTC)
    add(_asked(org, created_at=start), _asked(org, created_at=start - timedelta(microseconds=1)))
    week = _read(org)
    assert (week["first_day"], week["last_day"]) == (date(2026, 12, 17), date(2026, 12, 23))
    assert [day["day"] for day in week["days"]] == [date(2026, 12, n) for n in range(17, 24)]
    assert week["real_ai"]["questions"] == sum(m["requests"] for m in week["models"]) == 1
    assert _read(org, days=30)["real_ai"]["questions"] == 2
    # Late in the evening in London, the last day in India is already tomorrow.
    late = _read(org, offset=330, now=datetime(2026, 12, 23, 23, 0, tzinfo=UTC))
    assert late["last_day"] == date(2026, 12, 24)


# --- Models ---------------------------------------------------------------------------------------


def test_tokens_and_cost(tenants, add) -> None:
    org = tenants.org_a
    add(
        _asked(org, estimated_cost_usd=Decimal("0.00100000")),
        # A second check is one more request, and its tokens count as well.
        _asked(
            org,
            estimated_cost_usd=Decimal("0.00250000"),
            check_result="passed",
            check_ms=700,
            check_prompt_tokens=1200,
            check_completion_tokens=50,
        ),
        _asked(org, check_result="failed", check_ms=20_000),  # the check brought nothing
        _asked(org, outcome="error", prompt_tokens=None, completion_tokens=None),
        _not_asked(org, cache_result="exact"),  # nobody was asked
    )
    assert _read(org)["models"] == [
        {
            "provider": "gemini",
            "model": "flash",
            "requests": 6,
            "failed": 1,
            "prompt_tokens": 3 * 1000 + 1200,
            "completion_tokens": 3 * 100 + 50,
            "requests_without_tokens": 2,
            "estimated_cost_usd": 0.0035,
            "answers_without_cost": 2,
        }
    ]


def _step(org: str, position: int, **changes) -> WorkflowStep:
    """One request of a workflow."""
    row = {
        "organization_id": UUID(org),
        "position": position,
        "tool": "summarize_document",
        "action": "write",
        "status": "succeeded",
        "details": {},
        "provider": "gemini",
        "model": "flash",
        "prompt_tokens": 9000,
        "completion_tokens": 700,
        "created_at": NOW,
    }
    return WorkflowStep(**row | changes)


def test_requests_of_workflows_are_added(tenants, add) -> None:
    org = tenants.org_a
    unknown = {"prompt_tokens": None, "completion_tokens": None}
    add(
        _asked(org, estimated_cost_usd=Decimal("0.001")),
        _step(org, 1, action="read", provider=None, model=None, **unknown),  # asked nobody
        _step(org, 2, estimated_cost_usd=Decimal("0.002")),
        _step(org, 3, status="failed", **unknown),
        _step(org, 4, model="pro"),
        _step(org, 5, provider="fake", model="fake", **unknown),
        _step(org, 6, created_at=NOW - timedelta(days=7)),  # before the period
        _step(tenants.org_b, 7),
    )
    stats = _read(org)
    assert stats["real_ai"]["questions"] == 1
    assert stats["models"] == [
        {
            "provider": "gemini",
            "model": "flash",
            "requests": 3,
            "failed": 1,
            "prompt_tokens": 10_000,
            "completion_tokens": 800,
            "requests_without_tokens": 1,
            "estimated_cost_usd": 0.003,
            "answers_without_cost": 1,
        },
        {
            "provider": "gemini",
            "model": "pro",
            "requests": 1,
            "failed": 0,
            "prompt_tokens": 9000,
            "completion_tokens": 700,
            "requests_without_tokens": 0,
            "estimated_cost_usd": None,
            "answers_without_cost": 1,
        },
    ]


def test_unknown_tokens_are_not_zero(tenants, add) -> None:
    org = tenants.org_a
    add(_asked(org, prompt_tokens=None, completion_tokens=None))
    (model,) = _read(org)["models"]
    assert (model["prompt_tokens"], model["completion_tokens"]) == (None, None)
    assert (model["requests_without_tokens"], model["estimated_cost_usd"]) == (1, None)


# --- Documents ------------------------------------------------------------------------------------


def _job(org: str, seconds: float | None = None, *, created_at=NOW, **changes) -> list:
    document = Document(
        id=uuid4(),
        organization_id=UUID(org),
        storage_key=str(uuid4()),
        filename="policy.txt",
        mime_type="text/plain",
        size_bytes=1,
        checksum=uuid4().hex * 2,
    )
    job = {
        "organization_id": UUID(org),
        "document_id": document.id,
        "status": JobStatus.SUCCEEDED,
        "due_at": created_at,
        "created_at": created_at,
        "completed_at": None if seconds is None else created_at + timedelta(seconds=seconds),
    }
    return [document, IngestionJob(**job | changes)]


def test_processing(tenants, add) -> None:
    org = tenants.org_a
    for rows in (
        _job(org, 2),
        _job(org, 4),
        _job(org, 9),
        _job(org, 500, status="failed", error_code="no_text"),
        _job(org, 500, status="failed", error_code="no_text"),
        _job(org, 500, status="failed", error_code="processing_failed"),
        _job(org, status="queued", error_code="processing_failed"),  # will be tried again
        _job(org, status="running"),
        _job(org, 3, created_at=NOW - timedelta(days=8)),  # too old
    ):
        add(rows[0])
        add(rows[1])
    assert _read(org)["processing"] == {
        "succeeded": 3,
        "failed": 3,
        "unfinished": 2,
        "failures": [
            {"code": "no_text", "count": 2},
            {"code": "processing_failed", "count": 1},
        ],
        "median_seconds": 4.0,
        "p95_seconds": 9.0,
    }


# --- Who may see what -----------------------------------------------------------------------------


@pytest.fixture
def busy(tenants, add) -> None:
    """Org A was used a lot, Org B only once."""
    a, b = tenants.org_a, tenants.org_b
    now = datetime.now(UTC)
    add(*(_asked(a, created_at=now) for _ in range(5)), _asked(b, created_at=now, model="b-only"))
    for rows in (_job(a, 2, created_at=now), _job(a, 2, created_at=now)):
        add(rows[0])
        add(rows[1])


def _url(org: str) -> str:
    return f"/api/v1/organizations/{org}/analytics"


def test_only_admins_and_owners(tenants, new_user, busy) -> None:
    people = {role: new_user(role) for role in ("member", "admin", "owner")}
    for role, person in people.items():
        assert tenants.alice.add_member(tenants.org_a, person.email, role).status_code == 201
    codes = {role: p.http.get(_url(tenants.org_a)).status_code for role, p in people.items()}
    assert codes == {"member": 403, "admin": 200, "owner": 200}


def test_other_organizations_stay_hidden(tenants, busy, client) -> None:
    assert client.get(_url(tenants.org_a)).status_code == 401
    assert tenants.bob.http.get(_url(tenants.org_a)).status_code == 404
    mine = tenants.bob.http.get(_url(tenants.org_b)).json()
    assert mine["real_ai"]["questions"] == 1
    assert [model["model"] for model in mine["models"]] == ["b-only"]
    assert mine["processing"]["succeeded"] == 0


def test_the_database_hides_them_as_well(tenants, busy) -> None:
    """Even if the code named the wrong organization."""
    stats = _read(tenants.org_a, tenant=tenants.org_b, now=datetime.now(UTC))
    assert stats["real_ai"]["questions"] == 0
    assert (stats["models"], stats["processing"]["succeeded"]) == ([], 0)


@pytest.mark.parametrize("query", ["days=8", "days=0", "utc_offset_minutes=841", "days=x"])
def test_wrong_parameters(tenants, query) -> None:
    assert tenants.alice.http.get(f"{_url(tenants.org_a)}?{query}").status_code == 422


def test_default_period(tenants) -> None:
    assert len(tenants.alice.http.get(_url(tenants.org_a)).json()["days"]) == 30
    assert len(tenants.alice.http.get(f"{_url(tenants.org_a)}?days=90").json()["days"]) == 90
