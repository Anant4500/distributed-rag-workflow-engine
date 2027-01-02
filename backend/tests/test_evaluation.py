import json
import math
from collections import Counter

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.services.text_processing import chunk_pages, extract_pages
from scripts.eval import run
from scripts.eval.metrics import mean, percentile, precision, recall, reciprocal_rank
from tests.fakes import WordEmbedder

# --- Metrics, with results that can be checked by hand --------------------------------------------


def test_recall_counts_evidence_once() -> None:
    hits = [{0}, set(), {0}, {1}]  # the first evidence item is in two overlapping chunks
    assert recall(hits, 2, 1) == 0.5
    assert recall(hits, 2, 3) == 0.5
    assert recall(hits, 2, 4) == 1
    assert recall([], 1, 6) == 0


def test_precision_divides_by_k() -> None:
    assert precision([{0}, set(), {0}], 3) == pytest.approx(2 / 3)
    assert precision([{0}], 4) == 0.25  # empty places count as not relevant
    assert precision([set(), {0}], 1) == 0


def test_reciprocal_rank() -> None:
    assert reciprocal_rank([{0}, {1}], 6) == 1
    assert reciprocal_rank([set(), set(), {0}], 6) == pytest.approx(1 / 3)
    assert reciprocal_rank([set(), set(), {0}], 2) == 0  # relevant, but not within the first two
    assert reciprocal_rank([], 6) == 0


def test_percentile_is_a_measured_value() -> None:
    values = [5, 1, 4, 2, 3]
    assert percentile(values, 50) == 3
    assert percentile(values, 95) == 5
    assert percentile([7], 50) == 7
    assert mean([]) is None


# --- Dataset --------------------------------------------------------------------------------------


def test_questions_are_well_formed() -> None:
    questions = run.load_questions()
    assert len({q.id for q in questions}) == len({q.question for q in questions}) == len(questions)
    assert 50 <= len(questions) <= 100
    for question in questions:
        assert question.split in run.SPLITS
        assert question.type in run.TYPES
        unanswerable = question.type == "unanswerable"
        assert bool(question.evidence) != unanswerable, question.id
        assert bool(question.why) == unanswerable, question.id
    counts = Counter((q.type, q.split) for q in questions)
    for kind in run.TYPES:
        assert counts[kind, "tune"] == counts[kind, "test"]


def test_every_label_can_be_found() -> None:
    """A label that no chunk contains in full would count as a search mistake forever."""
    documents = run.load_documents()
    chunks = {
        name: chunk_pages(extract_pages(body.encode(), "text/plain"), len, 10_000, 1000)
        for name, body in documents.items()
    }
    for question in run.load_questions():
        for name, quote in question.evidence:
            assert documents[name].count(quote) == 1, (question.id, quote)
            assert any(quote in chunk.content for chunk in chunks[name]), (question.id, quote)


# --- From single questions to totals --------------------------------------------------------------


def _row(name: str, split: str, hits: list[set[int]], quotes: int, sent: int) -> dict:
    return {
        "id": name,
        "split": split,
        "type": "multi" if quotes == 2 else "exact" if quotes else "unanswerable",
        "quotes": quotes,
        "relevant": [[rank, sorted(found)] for rank, found in enumerate(hits, 1) if found],
        "metrics": run.score(hits, hits[:sent], quotes, 6),
        "mode": "vector",
        "run": 1,
        "embed_ms": [1.0, 2.0],
        "search_ms": [3.0, 4.0],
    }


def test_totals_of_a_mixed_split_match_a_calculation_by_hand() -> None:
    nothing: set[int] = set()
    rows = [
        _row("one passage, first", "tune", [{0}] + [nothing] * 5, 1, 6),
        _row("one passage, missed", "tune", [nothing] * 6, 1, 0),
        _row("two passages, at 1 and 4", "tune", [{0}, nothing, nothing, {1}], 2, 3),
        _row("no answer, 2 sent", "tune", [nothing] * 6, 0, 2),
        _row("no answer, none sent", "tune", [nothing] * 6, 0, 0),
    ]
    assert run.summarize(rows) == pytest.approx(
        {
            "answerable": 3,
            "unanswerable": 2,
            "first_relevant": 2 / 3,
            "recall@1": (1 + 0 + 0.5) / 3,  # two passages: the first result holds only one
            "recall@3": (1 + 0 + 0.5) / 3,
            "recall@6": (1 + 0 + 1) / 3,
            "recall@20": (1 + 0 + 1) / 3,
            "precision@6": (1 / 6 + 0 + 2 / 6) / 3,
            "mrr@6": (1 + 0 + 1) / 3,
            "recall_sent": (1 + 0 + 0.5) / 3,  # the fourth result was not sent
            "wrongly_empty": 1 / 3,
            "irrelevant_context": 1 / 2,
            "irrelevant_chunks": (2 + 0) / 2,
        }
    )


def test_runs_that_differ_are_reported() -> None:
    row = _row("a", "tune", [{0}], 1, 1)
    slower = {**row, "run": 2, "search_ms": [9.0, 9.0]}
    other = {**row, "run": 2, "relevant": [[2, [0]]]}
    same = run.build_report([row, slower], 1, "17")["results"]["vector"]
    assert same["same_quality_in_all_runs"] is True  # other times are no difference in quality
    assert same["latency"]["samples"] == 4
    assert same["latency"]["search_ms"] == {"p50": 4.0, "p95": 9.0}
    assert same["latency"]["total_ms"] == {"p50": 6.0, "p95": 11.0}  # of 4, 6, 10 and 11
    assert [r["search_ms"]["p95"] for r in same["latency_per_run"]] == [4.0, 9.0]
    different = run.build_report([row, other], 1, "17")["results"]["vector"]
    assert different["same_quality_in_all_runs"] is False


# --- The whole command ----------------------------------------------------------------------------


class TieFreeEmbedder(WordEmbedder):
    """WordEmbedder gives some passages exactly the same similarity, and PostgreSQL may return those
    in any order. Then two equal runs could differ by chance. So here each word has its own weight.
    The real model gave no such ties for these documents."""

    def embed(self, texts: list[str]):
        for vector in super().embed(texts):
            weighted = [x * (1 + math.sqrt(place) / 100) for place, x in enumerate(vector)]
            length = math.hypot(*weighted) or 1.0
            yield [x / length for x in weighted]


@pytest.fixture
def command(migrated_db, monkeypatch):
    """Run the command as a user would, but with the instant test embedder."""

    def call(*arguments: str) -> None:
        monkeypatch.setattr(run, "get_embedder", TieFreeEmbedder)
        monkeypatch.setattr(run, "REPEATS", 1)
        monkeypatch.setattr("sys.argv", ["run", *arguments])
        run.main()

    return call


@pytest.mark.integration
def test_command_compares_all_modes_and_stores_nothing(command, owner_engine, tmp_path) -> None:
    def rows_in_database() -> list[int]:
        with owner_engine.connect() as conn:
            return [
                conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
                for table in ("organizations", "documents", "document_chunks")
            ]

    before = rows_in_database(), get_settings().model_dump()
    file = tmp_path / "result.json"
    command("--runs", "2", "--save", str(file))
    assert (rows_in_database(), get_settings().model_dump()) == before

    report = json.loads(file.read_text(encoding="utf-8"))
    rows = report["questions"]
    expected = {(m, n, q.id) for m in run.MODES for n in (1, 2) for q in run.load_questions()}
    assert len(rows) == len(expected) == 360
    assert {(row["mode"], row["run"], row["id"]) for row in rows} == expected
    assert report["dataset"]["fingerprint"] == run.dataset_fingerprint()
    for mode, result in report["results"].items():
        assert result["same_quality_in_all_runs"] is True
        assert result["latency"]["samples"] == 120
        for split in run.SPLITS:
            summary = result["splits"][split]
            own = [r for r in rows if (r["mode"], r["run"], r["split"]) == (mode, 1, split)]
            assert (summary["answerable"], summary["unanswerable"], len(own)) == (24, 6, 30)
            # The stored ranks alone must be enough to check the totals.
            answerable = [r for r in own if r["quotes"]]
            first = sum(r["relevant"][:1] != [] and r["relevant"][0][0] == 1 for r in answerable)
            assert summary["first_relevant"] == pytest.approx(first / 24)
            places = sum(rank <= 6 for r in answerable for rank, _ in r["relevant"])
            assert summary["precision@6"] == pytest.approx(places / (24 * 6))
            assert summary["recall@1"] <= summary["recall@3"] <= summary["recall@6"]
            if mode == "vector":
                # Not in the other modes: there the similarity limit can remove chunks in the
                # middle, so that a later one moves up into the first six.
                assert summary["recall_sent"] <= summary["recall@6"]


@pytest.mark.integration
def test_tuning_never_shows_the_test_split(command, monkeypatch, capsys) -> None:
    asked = []
    measure = run.measure

    def watch(db, corpus, embedder, questions, **options):
        asked.extend(questions)
        return measure(db, corpus, embedder, questions, **options)

    monkeypatch.setattr(run, "measure", watch)
    command("--tune")
    assert {question.split for question in asked} == {"tune"}
    assert "hybrid n=20 k=60" in capsys.readouterr().out


@pytest.mark.parametrize("runs", ["0", "-1", "many"])
def test_senseless_run_counts_are_refused(runs, monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["run", "--runs", runs])
    with pytest.raises(SystemExit):
        run.main()
    assert "--runs" in capsys.readouterr().err


def test_results_are_never_overwritten(tmp_path, monkeypatch, capsys) -> None:
    file = tmp_path / "old.json"
    file.write_text("old")
    monkeypatch.setattr("sys.argv", ["run", "--save", str(file)])
    with pytest.raises(SystemExit):
        run.main()
    assert file.read_text() == "old"
    assert "never overwritten" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["ragengine", "ragengine_test"])
def test_measurements_never_use_the_development_database(name) -> None:
    settings = get_settings().model_copy(update={"postgres_db": name})
    run.use_test_database(settings)
    assert settings.postgres_db == "ragengine_test"
