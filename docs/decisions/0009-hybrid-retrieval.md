# ADR 0009 — Keyword search and merging two rankings

Status: implemented, not the default. `RETRIEVAL_MODE` is `vector` until the owner decides.
Reranking: tried as an experiment and **rejected** (see the last section). It is not part of the app.

## Why

Vector search finds similar meaning but can rank exact terms badly: for "Where should form CAL-7 be sent?" the
right passage came 5th. Keyword search finds exact words but not other words for the same thing. **Hybrid**
search runs both and merges the results. Measurements: [benchmark](../benchmarks/week6-retrieval.md).

## Keyword search

- Migration `0006` adds `document_chunks.content_tsv`, the words of each chunk, stemmed and without words like
  "the". It is a **generated column**: PostgreSQL fills it for old and new chunks and keeps it up to date, so no
  code can forget it and no document has to be processed again. The migration rewrites and locks the table.
- A chunk matches if it contains **at least one** word of the question. PostgreSQL's ready-made functions want
  all words, which whole questions almost never get.
- Each word goes through `phraseto_tsquery`. It treats the question as plain text, so signs like `!` or `-` have no
  special meaning, and the parts of a code like `E-207` must stand together.
- `ts_rank` orders the matches, and equal scores are ordered by similarity. So the order is fixed as long as
  two chunks differ in one of these values. If both are equal, for example for chunks with identical text,
  PostgreSQL does not guarantee which comes first.

**Limits.** English only. `ts_rank` does not know that a rare word says more than a common one (BM25 would).
`E207` does not match `E-207`. Spelling mistakes are not corrected.

## No text index, on purpose

The plan asked for a GIN index. PostgreSQL would never use it here. With row-level security (RLS), it must
check the tenant before it may run any operator that could leak data, and the text match `@@` is one of those
(`proleakproof` is false). So `@@` can never be the condition of an index. Measured with 30,500 chunks:

| One rare code | GIN index used? | Time |
|---|---|---|
| Table owner, not restricted by RLS | yes | 0.09 ms |
| `app_user`, restricted by RLS | no | 38 ms |
| `app_user`, sequential and index scans switched off | still no | 40 ms |

Repeat it with [keyword_index_plan.sql](../../backend/scripts/eval/keyword_index_plan.sql). The ways around it are a
function with the owner's rights, or declaring `@@` leakproof as a superuser. Both weaken tenant isolation for
speed we do not need yet.

Instead, the index on `(organization_id, document_id)` finds the organization's chunks, and the words are compared
for those only. The stored column is what makes this fast: 16 ms instead of 999 ms for 5,000 chunks.

## Merging: Reciprocal Rank Fusion (RRF)

Each search returns its best 20 chunks. A chunk's score is the sum of `1 / (k + rank)` over the lists it is in,
with `k = 60`. Only positions count, because similarities and text scores have different scales.

Example: 3rd in both lists gives `1/63 + 1/63 = 0.032`. 1st in only one list gives `1/61 = 0.016`. Being found by
both searches counts more than being first in one. Equal scores are ordered by similarity.

After merging, the same two rules as before apply: similarity of at least 0.5, then the best 6. So hybrid search
sends nothing whenever vector search would send nothing. It does not make the app better at saying "not found".

**Settings.** On the tune questions, `k` from 1 to 100 gave almost the same results (MRR 0.798 to 0.808), and so
did 40 candidates instead of 20. The usual values were kept. Ten variants of PostgreSQL's ranking functions
were tried as well. Some scored higher in hybrid mode (MRR up to 0.847), but without a consistent pattern, and
they made keyword search alone worse. With 24 questions that may be luck, so the simplest variant was kept.
The test of the ten variants was a one-time experiment: its raw results and script were not kept, so the 0.847
cannot be checked or repeated from this repository. The values for `k` and the candidates can, with `--tune`.

## Security

Both searches start from the same function, `_permitted_chunks`. It allows only the organization's own, finished
documents and, for an external model, only those with consent. Nothing is filtered only after merging. RLS
checks the organization again in the database. The second check of consent just before sending (ADR 0008) is
unchanged.

Tests check each search alone: with a connection that RLS does not restrict (only our filter can help), and
with a wrong filter (only RLS can help).

The tests themselves were checked with 12 deliberate mistakes, each in its own copy of the code, such as a
missing organization filter. At first, the tests caught 10 of 12. The other two showed gaps in the tests, neither
about access: signs in a question read as search commands, and the similarity limit applied after the cut to 6.
The tests were strengthened, and both missed mistakes were then caught. The complete set of 12 was not run
again together after that. This does not show that the tests would notice every possible mistake. The check was
done by hand and is not part of the repository.

## Cost

Realistic texts, random vectors, one laptop, 60 samples each, search only, median / p95 in ms:

| Chunks in the organization | vector | keyword | hybrid |
|---|---|---|---|
| 5,000 | 12 / 17 | 11 / 20 | 24 / 32 |
| 25,000 | 54 / 62 | 40 / 67 | 91 / 124 |

**These are one-time measurements**, like the 10% below. The raw timings and the script were not kept, so they
cannot be checked or repeated from this repository. Take them as a rough size, not as a benchmark. Raw timings
of a separate later run (vector and hybrid only, including turning the question into a vector, so higher) are in
[week6-reranker-cost.json](../benchmarks/week6-reranker-cost.json). Nothing larger than 25,000 chunks was measured.

- Time grows with the size of the organization, because every chunk is compared.
- The new column makes rows larger and vector search about 10% slower (47 to 52 ms with 25,000 chunks).

## Rejected: reranking

**Decision (2026-12-20): the app does not rerank.** It was built as an experiment, measured, and removed again.

**Idea.** A cross-encoder reads question and passage together, so it can judge better than comparing two
vectors. It is slow, so it only reordered the first 10 hybrid results. The model was
`Xenova/ms-marco-MiniLM-L-6-v2` (Apache 2.0, 91.7 MB), run locally through FastEmbed 0.10.0.

**Result** on the test split of dataset `524f74587ded`, compared with hybrid search
([all numbers](../benchmarks/week6-retrieval.md#reranker-experiment-rejected)):

| | hybrid | hybrid + reranker |
|---|---|---|
| Recall@6 | 0.958 | 0.917 |
| MRR@6 | 0.799 | 0.806 |
| First result is relevant | 17 of 24 | 17 of 24 |
| Question to results, 40 / 25,000 chunks (median) | 10 / 118 ms | 209 / 278 ms |
| Memory per process | | +170 MB |

**Reasons.**
- On test, 4 questions got better and 4 worse. Recall@6 did not improve; one question lost its passage.
- On tune it had looked much better (MRR@6 0.878 instead of 0.802), but that did not repeat.
- The extra time and memory are large, and another model would have to be deployed.

**When to reconsider.** The dataset is small and made up, so this shows that there was no reason to add
reranking, not that it never helps. It may be worth another try if a large, real collection often has the
right passage among the candidates but not among the first 6. The saved results
([quality](../benchmarks/week6-reranker.json), [cost](../benchmarks/week6-reranker-cost.json)) are there to compare with.
