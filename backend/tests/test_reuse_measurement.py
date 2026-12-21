"""The script that measures how much time a reused answer saves."""

import pytest

from app.core.config import get_settings
from app.services.answer_cache import get_answer_cache
from scripts.eval.live import temporary_organization
from scripts.eval.reuse import measure, summarize


class SameVector:
    """Everything is equally similar, so every question finds passages."""

    max_tokens = 512

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts):
        for _ in texts:
            yield [1.0] * 384


def test_summary() -> None:
    assert summarize([float(n) for n in range(100, 0, -1)]) == {
        "answers": 100,
        "median_ms": 50.5,
        "p95_ms": 95.0,
    }
    assert summarize([3.0]) == {"answers": 1, "median_ms": 3.0, "p95_ms": 3.0}


@pytest.mark.integration
def test_each_kind_is_timed_and_nothing_stays(tenants, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "answer_cache", "semantic")
    cache = get_answer_cache()
    questions = ["How many days of vacation do employees get?", "Who approves travel expenses?"]
    with temporary_organization(SameVector(), "documents") as (db, context):
        results = measure(db, context, SameVector(), cache, questions, rounds=2)
        assert not any(cache._redis.exists(key) for key in cache._keys(context.organization_id))
    assert {name: row["answers"] for name, row in results.items()} == {
        "off": 4,
        "miss": 4,
        "exact": 4,
        "semantic": 4,
    }
