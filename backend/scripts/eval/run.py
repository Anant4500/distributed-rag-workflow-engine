"""Measure how well the search finds the right passages. See README.md in this folder.

    uv run python -m scripts.eval.run --tune                       # try settings, tune split only
    uv run python -m scripts.eval.run                              # compare all modes, both splits
    uv run python -m scripts.eval.run --runs 3 --save results.json # repeat, keep every single value

Documents go through the app's own chunking, embedding and search, as the app's own database
user. Everything happens in one transaction of the TEST database that is rolled back at the end,
so nothing is stored. No language model is used, and nothing is sent anywhere.
"""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import insert, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_sessionmaker, set_tenant_context
from app.models import Color, Document, DocumentChunk, DocumentStatus, Organization, Role
from app.security.dependencies import OrgContext
from app.services.embeddings import MODEL_DIMENSIONS, Embedder, get_embedder
from app.services.ingestion import index_version
from app.services.join_codes import new_join_code
from app.services.retrieval import RetrievedChunk, search
from app.services.text_processing import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    chunk_pages,
    extract_pages,
    texts_to_embed,
)
from scripts.eval.metrics import mean, percentile, precision, recall, reciprocal_rank

FOLDER = Path(__file__).parent
SPLITS = ("tune", "test")
TYPES = ("exact", "paraphrase", "lookalike", "multi", "unanswerable")
MODES = ("vector", "keyword", "hybrid")
RANK_DEPTH = 20  # how far down the ranking is looked at
REPEATS = 5  # each question is timed this often, for every mode and in every run
TUNE_K = (1, 5, 10, 20, 40, 60, 100)
TUNE_CANDIDATES = (20, 40)

# Copied into each result file, so that it can be understood on its own. See also README.md.
DEFINITIONS = {
    "first_relevant": "1 if the first result holds an expected quote, else 0; the average is the "
    "share of answerable questions with a relevant first result",
    "recall@k": "share of a question's expected quotes found in the first k results, before the "
    "similarity limit; averaged over answerable questions. A question that needs two passages "
    "scores at most 0.5 for k = 1",
    "precision@k": "share of the first k places that hold a chunk with an expected quote; averaged "
    "over answerable questions",
    "mrr@k": "1 / rank of the first relevant chunk, 0 if it is not in the first k; averaged over "
    "answerable questions",
    "recall_sent": "recall of the chunks the app would really use: top_k, after the limit",
    "wrongly_empty": "share of answerable questions for which nothing passes the limit",
    "irrelevant_context": "share of unanswerable questions for which at least one chunk passes the "
    "limit; NOT the rate of failures to abstain, which needs a language model",
    "irrelevant_chunks": "chunks that pass the limit per unanswerable question, averaged",
    "embed_ms": "time to turn the question into a vector",
    "search_ms": "time of the app's whole search for this mode, including merging",
    "total_ms": "embed_ms + search_ms of the same sample: what a user waits for before the answer "
    "is written",
    "p50, p95": "nearest-rank percentiles over all samples of all runs",
    "questions.relevant": "[rank, [numbers of the expected quotes in that chunk]] for every "
    f"relevant chunk among the first {RANK_DEPTH} results, before the similarity limit",
}
LIMITS = [
    "Measures search only. No language model ran, so nothing is said about answers or abstention.",
    "Documents and questions are made up, by one author, in English plain text.",
    "Small collection: recall is easier and latency lower than with thousands of chunks.",
    "One computer, one request at a time, warm database. Other programs may have been running.",
    "Repeated runs show that the result is reproducible, not that it is statistically certain.",
    "Some questions are easier than their type suggests: see VALIDATION.md.",
    "Keyword search orders equal scores by similarity, and every mode uses the similarity limit.",
]

VERSIONS = """
    SELECT current_setting('server_version')
        || ', pgvector ' || (SELECT extversion FROM pg_extension WHERE extname = 'vector')
"""


# --- Dataset --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Question:
    id: str
    split: str
    type: str
    question: str
    evidence: list[tuple[str, str]]  # (file name, exact quote that answers the question)
    why: str = ""  # for unanswerable questions: why the documents do not answer it


def load_documents(folder: str = "documents") -> dict[str, str]:
    paths = sorted((FOLDER / folder).glob("*.txt"))
    return {path.name: path.read_text(encoding="utf-8") for path in paths}


def load_questions() -> list[Question]:
    lines = (FOLDER / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    return [Question(**{**row, "evidence": [tuple(e) for e in row["evidence"]]}) for row in rows]


def dataset_fingerprint() -> str:
    """Changes whenever a document, question or label changes, so results can be matched to it."""
    content = {
        "documents": load_documents(),
        "questions": [vars(question) for question in load_questions()],
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:12]


# --- Loading into the database --------------------------------------------------------------------


def use_test_database(settings: Settings) -> None:
    """Call it before the first query: never the development database."""
    if not settings.postgres_db.endswith("_test"):
        settings.postgres_db += "_test"


def add_corpus(
    db: Session, embedder: Embedder, folder: str = "documents", *, external_ai_allowed: bool = False
) -> tuple[OrgContext, dict[UUID, str], int]:
    """Create a temporary organization with all documents. The caller must roll back."""
    context = OrgContext(organization_id=uuid4(), user_id=uuid4(), role=Role.MEMBER)
    set_tenant_context(db, user_id=None, organization_id=context.organization_id)
    db.execute(
        insert(Organization).values(
            id=context.organization_id,
            name="Evaluation",
            slug=f"evaluation-{uuid4()}",
            color=Color.GREEN,
            join_code=new_join_code("Evaluation"),
        )
    )
    filenames, chunk_count = {}, 0
    for filename, content in load_documents(folder).items():
        data = content.encode()
        pages = extract_pages(data, "text/plain")
        chunks = chunk_pages(pages, embedder.count_tokens, embedder.max_tokens, 1000)
        document = Document(
            id=uuid4(),
            organization_id=context.organization_id,
            storage_key=f"evaluation/{uuid4()}",
            filename=filename,
            mime_type="text/plain",
            size_bytes=len(data),
            checksum=hashlib.sha256(data).hexdigest(),
            status=DocumentStatus.READY,
            index_version=index_version(),
            external_ai_allowed=external_ai_allowed,
        )
        db.add(document)
        db.flush()
        texts = texts_to_embed(chunks, embedder.count_tokens, embedder.max_tokens)
        vectors = embedder.embed(texts)
        db.execute(
            insert(DocumentChunk),
            [
                {
                    "organization_id": context.organization_id,
                    "document_id": document.id,
                    "chunk_index": index,
                    "page_number": chunk.page_number,
                    "content": chunk.content,
                    "embedding": vector,
                }
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ],
        )
        filenames[document.id] = filename
        chunk_count += len(chunks)
    return context, filenames, chunk_count


# --- Measuring ------------------------------------------------------------------------------------


@contextmanager
def retrieval_settings(**values) -> Iterator[None]:
    """Change the app's own settings for a while, for example `mode="hybrid"`."""
    settings = get_settings()
    before = {name: getattr(settings, f"retrieval_{name}") for name in values}
    try:
        for name, value in values.items():
            setattr(settings, f"retrieval_{name}", value)
        yield
    finally:
        for name, value in before.items():
            setattr(settings, f"retrieval_{name}", value)


def score(hits: list[set[int]], sent: list[set[int]], evidence_count: int, k: int) -> dict:
    """What one question adds to each average. Definitions: README.md.

    `hits` is the pure ranking, `sent` what the app would use. Both list, for each chunk, the
    expected quotes in it. Questions without an answer count only for the last two metrics.
    """
    if not evidence_count:
        return {"irrelevant_context": int(bool(sent)), "irrelevant_chunks": len(sent)}
    return {
        "first_relevant": int(bool(hits) and bool(hits[0])),
        **{f"recall@{n}": recall(hits, evidence_count, n) for n in (1, 3, k, RANK_DEPTH)},
        f"precision@{k}": precision(hits, k),
        f"mrr@{k}": reciprocal_rank(hits, k),
        "recall_sent": recall(sent, evidence_count, k),
        "wrongly_empty": int(not sent),
    }


def measure(
    db: Session,
    corpus: tuple[OrgContext, dict[UUID, str], int],
    embedder: Embedder,
    questions: list[Question],
    *,
    repeats: int,
) -> list[dict]:
    """Ask every question with the current settings. Returns one row per question."""
    context, filenames, _ = corpus
    k = get_settings().retrieval_top_k

    def find(question: str, vector: list[float]) -> list[RetrievedChunk]:
        return search(db, context, question, vector, for_external_ai=False)

    def quotes_in(question: Question, chunk: RetrievedChunk) -> set[int]:
        return {
            number
            for number, (filename, quote) in enumerate(question.evidence)
            if filenames[chunk.document_id] == filename and quote in chunk.content
        }

    find("warm-up", next(embedder.embed(["warm-up"])))  # the first call is slower
    rows = []
    for question in questions:
        vector = next(embedder.embed([question.question]))
        # The same search without its similarity limit and deeper: the pure ranking.
        with retrieval_settings(top_k=RANK_DEPTH, min_similarity=-1):
            ranked = find(question.question, vector)
        sent = find(question.question, vector)
        hits = [quotes_in(question, chunk) for chunk in ranked]
        sent_hits = [quotes_in(question, chunk) for chunk in sent]
        embed_ms, search_ms = [], []
        for _ in range(repeats):
            started = time.perf_counter()
            vector = next(embedder.embed([question.question]))
            embedded = time.perf_counter()
            find(question.question, vector)
            embed_ms.append(round((embedded - started) * 1000, 3))
            search_ms.append(round((time.perf_counter() - embedded) * 1000, 3))
        rows.append(
            {
                "id": question.id,
                "split": question.split,
                "type": question.type,
                "quotes": len(question.evidence),
                "results": len(ranked),
                "relevant": [[rank, sorted(found)] for rank, found in enumerate(hits, 1) if found],
                f"relevant_in_first_{k}": sum(bool(found) for found in hits[:k]),
                "sent": len(sent),
                "relevant_sent": sum(bool(found) for found in sent_hits),
                "first_similarity": round(ranked[0].similarity, 3) if ranked else None,
                "metrics": score(hits, sent_hits, len(question.evidence), k),
                "embed_ms": embed_ms,
                "search_ms": search_ms,
            }
        )
    return rows


def summarize(rows: list[dict]) -> dict:
    """Average what the questions add. Each metric counts only the questions that have it."""
    values: dict[str, list] = {}
    for row in sorted(rows, key=lambda row: row["quotes"] == 0):
        for name, value in row["metrics"].items():
            values.setdefault(name, []).append(value)
    return {
        "answerable": sum(row["quotes"] > 0 for row in rows),
        "unanswerable": sum(row["quotes"] == 0 for row in rows),
        **{name: mean(numbers) for name, numbers in values.items()},
    }


def latency(rows: list[dict]) -> dict:
    samples = {name: [ms for row in rows for ms in row[name]] for name in ("embed_ms", "search_ms")}
    samples["total_ms"] = [sum(pair) for pair in zip(*samples.values(), strict=True)]
    result: dict = {"samples": len(samples["total_ms"])}
    for name, values in samples.items():
        result[name] = {p: round(percentile(values, int(p[1:])), 2) for p in ("p50", "p95")}
    return result


# --- Report ---------------------------------------------------------------------------------------


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603 (only called with fixed arguments, see below)
            ["git", *args],  # noqa: S607 (a developer tool: the Git on the PATH is the right one)
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None  # for example inside the container, which has no Git


def _quality(rows: list[dict]) -> list[dict]:
    """Everything about the rows except the time they took and the run they belong to."""
    ignored = ("run", "embed_ms", "search_ms")
    return [{key: value for key, value in row.items() if key not in ignored} for row in rows]


def build_report(rows: list[dict], chunk_count: int, database: str) -> dict:
    """Calculate all results from the rows, so that totals and rows can never disagree."""
    settings = get_settings()
    changes = _git("status", "--porcelain", "--", "app", "migrations")
    runs = sorted({row["run"] for row in rows})
    results = {}
    for mode in dict.fromkeys(row["mode"] for row in rows):
        by_run = [[r for r in rows if r["mode"] == mode and r["run"] == run] for run in runs]
        first = by_run[0]
        results[mode] = {
            "same_quality_in_all_runs": all(_quality(r) == _quality(first) for r in by_run),
            "splits": {s: summarize([r for r in first if r["split"] == s]) for s in SPLITS},
            # Both splits together: one type has too few questions per split to mean anything.
            "types": {t: summarize([r for r in first if r["type"] == t]) for t in TYPES},
            "latency": latency([row for run_rows in by_run for row in run_rows]),
            "latency_per_run": [latency(run_rows) for run_rows in by_run],
        }
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "uncommitted_app_changes": None if changes is None else bool(changes),
        "environment": {
            "system": platform.platform(),
            "processor": platform.processor(),
            "cpu_threads": os.cpu_count(),
            "python": platform.python_version(),
            "postgres": database,
        },
        "dataset": {
            "fingerprint": dataset_fingerprint(),
            "documents": len(load_documents()),
            "chunks": chunk_count,
            "questions": len({row["id"] for row in rows}),
        },
        "settings": {
            "embedding_model": settings.embedding_model,
            "embedding_dimensions": MODEL_DIMENSIONS[settings.embedding_model],
            "vector_search": "cosine distance, exact (compares every chunk of the organization)",
            "keyword_search": "PostgreSQL 'english', any word of the question, ts_rank",
            "chunk_size": CHUNK_SIZE,
            "chunk_overlap": CHUNK_OVERLAP,
            "top_k": settings.retrieval_top_k,
            "min_similarity": settings.retrieval_min_similarity,
            "candidates_per_search": settings.retrieval_candidates,
            "rrf_k": settings.retrieval_rrf_k,
            "rank_depth": RANK_DEPTH,
            "language_model": None,
        },
        "runs": len(runs),
        "timings_per_question_mode_and_run": REPEATS,
        "results": results,
        "definitions": DEFINITIONS,
        "limits": LIMITS,
        "questions": rows,
    }


def to_json(report: dict) -> str:
    """Readable JSON, with one line per question, mode and run."""
    rows = ",\n    ".join(json.dumps(row) for row in report["questions"])
    rest = json.dumps({**report, "questions": "ROWS"}, indent=2)
    return rest.replace('"ROWS"', f"[\n    {rows}\n  ]") + "\n"


def _format(value) -> str:
    return "-" if value is None else f"{value:.3f}" if isinstance(value, float) else str(value)


def _table(title: str, columns: dict[str, dict]) -> None:
    print(f"\n{title:26}" + "".join(f"{name:>12}" for name in columns))
    for metric in dict.fromkeys(name for column in columns.values() for name in column):
        values = (_format(column.get(metric)) for column in columns.values())
        print(f"{metric:26}" + "".join(f"{value:>12}" for value in values))


def print_tune_questions(report: dict) -> None:
    """Only the tune split: looking at single test questions would invite tuning to them."""
    print("\nTune split: rank of the first relevant chunk")
    print("".join(f"{mode:>9}" for mode in report["results"]))
    ranks: dict[str, dict[str, int | None]] = {}
    for row in report["questions"]:
        if row["split"] == "tune" and row["run"] == 1 and row["quotes"]:
            found = row["relevant"][0][0] if row["relevant"] else None
            ranks.setdefault(row["id"], {})[row["mode"]] = found
    asked = {question.id: question.question for question in load_questions()}
    for name, by_mode in ranks.items():
        print("".join(f"{_format(r):>9}" for r in by_mode.values()) + f"  {name}  {asked[name]}")


def print_report(report: dict) -> None:
    data, results = report["dataset"], report["results"]
    print(
        f"Dataset {data['fingerprint']}: {data['documents']} documents, {data['chunks']} chunks, "
        f"{data['questions']} questions. Runs: {report['runs']}"
    )
    for split in SPLITS:
        _table(f"Split: {split}", {mode: r["splits"][split] for mode, r in results.items()})
    for kind in TYPES:
        _table(f"Both splits, {kind}", {mode: r["types"][kind] for mode, r in results.items()})
    print()
    for mode, result in results.items():
        print(
            f"{mode:8} same quality in all runs: {result['same_quality_in_all_runs']}, latency "
            f"{json.dumps(result['latency'])}"
        )


# --- Commands -------------------------------------------------------------------------------------


@contextmanager
def temporary_corpus(embedder: Embedder):
    """A session with the evaluation documents in it. They are rolled back at the end."""
    with get_sessionmaker()() as db:
        try:
            yield db, add_corpus(db, embedder)
        finally:
            db.rollback()


def compare_modes(embedder: Embedder, runs: int) -> dict:
    questions, rows, chunk_count, database = load_questions(), [], 0, ""
    for run in range(1, runs + 1):
        with temporary_corpus(embedder) as (db, corpus):
            chunk_count, database = corpus[2], db.execute(text(VERSIONS)).scalar_one()
            # Another mode starts each time, so that none always gets the coldest caches.
            for step in range(len(MODES)):
                mode = MODES[(run - 1 + step) % len(MODES)]
                with retrieval_settings(mode=mode):
                    measured = measure(db, corpus, embedder, questions, repeats=REPEATS)
                rows += [{"mode": mode, "run": run, **row} for row in measured]
    rows.sort(key=lambda row: (MODES.index(row["mode"]), row["run"]))  # keeps question order
    return build_report(rows, chunk_count, database)


def tune(embedder: Embedder) -> list[tuple[str, dict]]:
    """Try settings of the hybrid search. Sees only the tune split, on purpose."""
    questions = [question for question in load_questions() if question.split == "tune"]
    options = [(mode, {"mode": mode}) for mode in ("vector", "keyword")] + [
        (f"hybrid n={n} k={k}", {"mode": "hybrid", "candidates": n, "rrf_k": k})
        for n in TUNE_CANDIDATES
        for k in TUNE_K
    ]
    results = []
    with temporary_corpus(embedder) as (db, corpus):
        for name, values in options:
            with retrieval_settings(**values):
                rows = measure(db, corpus, embedder, questions, repeats=0)
            results.append((name, summarize(rows)))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate document search.")
    parser.add_argument("--tune", action="store_true", help="try settings on the tune split only")
    parser.add_argument("--details", action="store_true", help="show the tune split's questions")
    parser.add_argument("--save", type=Path, help="write the full result to this new JSON file")
    parser.add_argument("--runs", type=int, default=1, help="how often to repeat everything")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.save and args.save.exists():
        parser.error(f"{args.save} exists; results are never overwritten")

    settings = get_settings()
    use_test_database(settings)
    embedder = get_embedder()
    if args.tune:
        columns = ("first_relevant", "recall@1", "recall@3", "recall@6", "precision@6", "mrr@6")
        print(f"{'Tune split only':20}" + "".join(f"{name:>16}" for name in columns))
        for name, summary in tune(embedder):
            print(f"{name:20}" + "".join(f"{_format(summary[c]):>16}" for c in columns))
        return
    report = compare_modes(embedder, args.runs)
    print_report(report)
    if args.details:
        print_tune_questions(report)
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(to_json(report), encoding="utf-8")
        print(f"\nSaved to {args.save}")


if __name__ == "__main__":
    main()
