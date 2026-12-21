# Week 6: search quality

**Status:** vector, keyword and hybrid search compared and approved. The app uses vector search by default.
Reranking was tried and **rejected**; it is not part of the app. Its [results](#reranker-experiment-rejected) are kept as a record.

Full result, with every question and timing: [week6-comparison.json](week6-comparison.json). Exact definitions:
[evaluation README](../../backend/scripts/eval/README.md). How the searches work:
[ADR 0009](../decisions/0009-hybrid-retrieval.md).

**Measured with version 1 of the chunker.** Version 2 cuts documents differently. One run with it, on the same
questions, is in [passage-splitting-v2.json](passage-splitting-v2.json):

| Split, mode | Recall@6, v1 -> v2 | MRR@6, v1 -> v2 | First result relevant, v1 -> v2 |
|---|---|---|---|
| tune, vector | 0.958 -> 0.958 | 0.758 -> 0.755 | 16 -> 15 of 24 |
| tune, keyword | 0.958 -> 0.958 | 0.821 -> 0.847 | 18 -> 19 of 24 |
| tune, hybrid | 0.958 -> 0.958 | 0.802 -> 0.842 | 17 -> 19 of 24 |
| test, vector | 0.875 -> 0.917 | 0.722 -> 0.713 | 15 -> 14 of 24 |
| test, keyword | 0.875 -> 0.833 | 0.772 -> 0.760 | 17 -> 17 of 24 |
| test, hybrid | 0.958 -> 0.958 | 0.799 -> 0.802 | 17 -> 17 of 24 |

**The same 60 questions were used again, including the test split.** So this shows only that search did not
clearly change on these questions. It is not an independent test of version 2. The results file does not name the
chunker version; it was measured with version 2.

**Since Week 7, version 4 is used.** It cuts at paragraphs and adds titles to the vectors: [its measurements](passages.md).
Everything below was measured before that.

**Version 3 was not measured separately.** It only changes how underlined titles are split. None of the 14 documents
here has one: their passages are the same as with version 2, so its results still apply. For the same reason, they
say nothing about the effect of that change.

These are differences of one or two questions, in both directions: no proof of better or worse search. These
documents have no numbered headings, so they do not show the effect of that rule. Everything below is version 1.

## Results

**Test split** (24 questions with an answer, 6 without). It was measured only after all settings were fixed.

| Metric | vector | keyword | hybrid |
|---|---|---|---|
| First result is relevant | 15 of 24 | 17 of 24 | 17 of 24 |
| Recall@1 (best possible: 0.938) | 0.583 | 0.667 | 0.667 |
| Recall@3 | 0.833 | 0.833 | 0.854 |
| Recall@6 | 0.875 | 0.875 | **0.958** |
| MRR@6 | 0.722 | 0.772 | **0.799** |
| Precision@6 (best possible: 0.215) | 0.188 | 0.194 | 0.208 |
| No answer exists, but passages pass the limit | 4 of 6 | 4 of 6 | 4 of 6 |

**Tune split** (24 and 6). Settings were chosen here, so these numbers are less trustworthy.

| Metric | vector | keyword | hybrid |
|---|---|---|---|
| First result is relevant | 16 of 24 | 18 of 24 | 17 of 24 |
| Recall@1 (best possible: 0.938) | 0.604 | 0.688 | 0.646 |
| Recall@3 | 0.792 | 0.854 | 0.833 |
| Recall@6 | 0.958 | 0.958 | 0.958 |
| MRR@6 | 0.758 | 0.821 | 0.802 |
| Precision@6 (best possible: 0.208) | 0.194 | 0.201 | 0.201 |
| No answer exists, but passages pass the limit | 6 of 6 | 5 of 6 | 6 of 6 |

**Rank of the first relevant passage, hybrid compared with vector** (within the first 6):

| | better | same | worse |
|---|---|---|---|
| tune | 4 | 20 | 0 |
| test | 6 | 17 | 1 |

**By type of question**, both splits, MRR@6:

| | vector | keyword | hybrid |
|---|---|---|---|
| exact terms (14) | 0.836 | 0.964 | 0.917 |
| paraphrase (16) | 0.620 | 0.552 | 0.667 |
| look-alike documents (12) | 0.715 | 0.867 | 0.785 |
| two passages needed (6) | 0.889 | 0.917 | 0.917 |

**Time of the whole search**, 900 samples per mode:

| | vector | keyword | hybrid |
|---|---|---|---|
| 40 chunks (this collection), p50 / p95 | 2.7 / 3.1 ms | 3.5 / 4.2 ms | 5.9 / 6.9 ms |

Turning the question into a vector takes another 4 ms in every mode. Larger collections: see ADR 0009. With
25,000 chunks, hybrid search takes about 91 ms and vector search 54 ms (median). These two values are
one-time measurements: their raw timings were not kept, and they cannot be repeated from this repository.

All 3 runs gave exactly the same quality for every question. The vector results are identical to the approved
baseline, for every question.

## What this shows

- **Hybrid was better than vector search on both splits**, and worse for only 1 of 48 questions. On the test
  split it found 2 more passages among the first 6.
- **This is a small sample.** 2 questions more or less are enough to change the picture. It is a good sign, not a
  proof.
- **Keyword search alone is better than hybrid for exact terms and look-alikes**, and on the whole tune split.
  It is worse for paraphrases. Hybrid is never the weakest, and the best for paraphrases.
- **Keyword search probably looks better here than in real use.** The questions were written by someone who
  knew the documents, and the review made several of them use the same words as their passage.
- **Hybrid does not help with questions that have no answer.** It uses the same similarity limit.
- This measures **search only**, not answers and not abstention. No language model ran.

## Reranker experiment (rejected)

**This is history: the app has no reranker, and its code was removed after the decision below.** The
measurements are kept unchanged, in case the question comes up again.

In the experiment, a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`) read the question together with each of the
first 10 hybrid results and reordered them. Files: [results](week6-reranker.json), [cost](week6-reranker-cost.json).

**Test split**, measured once, after the configuration was fixed:

| Metric | vector | hybrid | hybrid + reranker |
|---|---|---|---|
| First result is relevant | 15 of 24 (62.5%) | 17 of 24 (70.8%) | 17 of 24 (70.8%) |
| Recall@1 | 0.583 | 0.667 | 0.667 |
| Recall@3 | 0.833 | 0.854 | 0.896 |
| Recall@6 | 0.875 | **0.958** | 0.917 |
| MRR@6 | 0.722 | 0.799 | 0.806 |
| Precision@6 | 0.188 | 0.208 | 0.201 |
| No answer exists, but passages pass the limit | 4 of 6 | 4 of 6 | 4 of 6 |

**Tune split**:

| Metric | vector | hybrid | hybrid + reranker |
|---|---|---|---|
| First result is relevant | 16 of 24 (66.7%) | 17 of 24 (70.8%) | 20 of 24 (83.3%) |
| Recall@1 | 0.604 | 0.646 | 0.792 |
| Recall@3 | 0.792 | 0.833 | 0.896 |
| Recall@6 | 0.958 | 0.958 | 0.958 |
| MRR@6 | 0.758 | 0.802 | 0.878 |
| Precision@6 | 0.194 | 0.201 | 0.201 |
| No answer exists, but passages pass the limit | 6 of 6 | 6 of 6 | 6 of 6 |

**By type of question**, both splits. "Better" and "worse" compare the reranker with hybrid search, by the rank
of the first relevant passage within the first 6:

| | MRR@6 vector | hybrid | + reranker | better | same | worse | Recall@6 hybrid | + reranker |
|---|---|---|---|---|---|---|---|---|
| exact terms (14) | 0.836 | 0.917 | 1.000 | 2 | 12 | 0 | 1.000 | 1.000 |
| paraphrase (16) | 0.620 | 0.667 | 0.703 | 2 | 11 | 3 | 0.875 | 0.812 |
| look-alikes (12) | 0.715 | 0.785 | 0.875 | 4 | 6 | 2 | 1.000 | 1.000 |
| two passages (6) | 0.889 | 0.917 | 0.778 | 1 | 3 | 2 | 1.000 | 1.000 |
| **tune** (24) | 0.758 | 0.802 | 0.878 | 5 | 16 | 3 | 0.958 | 0.958 |
| **test** (24) | 0.722 | 0.799 | 0.806 | 4 | 16 | 4 | 0.958 | 0.917 |

**Questions without an answer (12):** no change. The same passages pass the similarity limit, only in another
order. The reranker's own score does not help either: the best score of questions *without* an answer reached
4.8, while half of the questions *with* an answer stayed below 3. No limit on that score would separate them.

**Time from question to results**, p50 / p95 in ms:

| Chunks | vector | hybrid | hybrid + reranker |
|---|---|---|---|
| 40 (900 samples each) | 7 / 9 | 10 / 13 | 209 / 242 |
| 5,000 (60 samples) | 24 / 28 | 35 / 43 | 179 / 213 |
| 25,000 (60 samples) | 75 / 86 | 118 / 156 | 278 / 333 |
| 5,000, with 4 users at once (60 samples) | 35 / 47 | 45 / 58 | 452 / 518 |

These times include turning the question into a vector. That step also slows down the search right after it
(see "Busy threads"), so they are higher than the search times in ADR 0009. The larger collections consist of random
sentences with random vectors.

**Resources** (3 new processes, almost equal):

| | |
|---|---|
| Download | 91.7 MB: model file 91.0 MB, the rest is the tokenizer. FastEmbed states 80 MB |
| Loading, files already on the computer | 0.16 s, at the start of the app. Not measured directly after a reboot |
| First use / later uses, 10 passages | 223 to 267 ms / 167 to 187 ms |
| Memory of the process | 274 MB without, 368 MB loaded, 444 MB after use: **+170 MB** per process |
| Processor time per question | 0.7 s for 10 passages, plus 1.3 s of waiting; the embedding model needs 0.05 s, plus 4 s of waiting |

**Busy threads.** After each use, both models keep their processor threads busy for about half a second, waiting for
more work. So right after the question was embedded, the reranker had to share the processor. It was limited
to 4 threads for this reason (184 ms instead of 284 ms). Even in the best case, with the embedding model
limited to 2 threads, it needed 120 ms. The 184, 284 and 120 ms are one-time measurements: their raw timings and
script were not kept, so they cannot be checked or repeated from this repository.

### What this shows

- **The gain on tune did not repeat on test.** There, 4 questions got better and 4 worse, and the first
  result was right just as often. One question lost its passage from the first 6.
- **Exact terms and look-alikes got better**, paraphrases and questions with two passages were mixed or worse.
  These groups are small and contain both splits, so this is an observation, not a proof.
- **It costs far more than it brings here:** 5 to 20 times the time of hybrid search for up to 5,000 chunks,
  2.4 times for 25,000, and ten times with several users.

### Decision

**Reranking was left out (2026-12-20).** On the test split it made some questions better and as many worse, and
it did not improve Recall@6 over hybrid search. That does not justify the extra time, memory and model to deploy. Look at it again if a collection is so large that the right
passage is often found but not among the first 6, and measure it with real questions.

### Configuration of the experiment

| | |
|---|---|
| Model | `Xenova/ms-marco-MiniLM-L-6-v2`, revision `a0914435`, SHA-256 of the model file `c623d0bc…2881870` (complete in the result file) |
| Software | FastEmbed 0.10.0, ONNX Runtime 1.32.0, processor only, 4 threads |
| Candidates | the first 10 of the merged list (20 from each search, RRF with k = 60) |
| Afterwards, as in all modes | similarity at least 0.5, then the best 6 |
| Dataset | `524f74587ded`, 30 tune and 30 test questions, 3 runs |

The number of candidates was chosen on tune. The rule was fixed first: the highest MRR@6 wins, and within 0.02 the
smaller number. 10, 20 and 40 gave the same values. FastEmbed always downloads the newest version of a model, so compare the
checksum when repeating this.

In all 3 runs, the quality was identical for every question. The vector and hybrid results are identical to the
approved comparison above, for every question.

## Configuration of the comparison

| | |
|---|---|
| Date, code | 2026-12-19; commit `678efcb` plus the uncommitted changes of Week 6 |
| Dataset | version `524f74587ded`: 14 made-up documents, 40 chunks, 60 questions (30 tune, 30 test) |
| Vector search | `BAAI/bge-small-en-v1.5`, 384 dimensions, local; cosine, exact |
| Keyword search | PostgreSQL `english`, any word of the question, `ts_rank` |
| Merge | RRF with k = 60, 20 candidates from each search |
| All modes | top 6; similarity at least 0.5; chunks of 1000 characters, 150 overlap |
| Computer | Intel Core i5-13450HX, 16 threads, 24 GB RAM, Windows 11; Python 3.12.5 |
| Database | PostgreSQL 17.12 with pgvector 1.0.0, in Docker |
| Load | one request at a time, warm database; normal programs were running |

## Limits

- Small, made-up collection, written by one author. Scores would probably be lower with thousands of chunks.
- One answerable question moves recall by up to 4 points, one unanswerable question its share by 17.
- Equal runs show that the result is reproducible, not that it is statistically certain.
- **The test split is no longer an independent holdout.** The same questions were used for the vector baselines,
  for the comparison of vector, keyword and hybrid search, for the reranker experiment, and for version 2 of the
  chunker. Settings were chosen on tune only, but the test results are known now and could influence later
  decisions. Repeated tuning against them would make the numbers look better than search really is. The results
  here stay valid as a record. Future tuning or optimization should be confirmed with new, independent questions.
- Some questions are easier than their type suggests: see the
  [validation report](../../backend/scripts/eval/VALIDATION.md).

## Repeat it

The test database must exist; the first command creates it. Use a new file name.

```powershell
cd backend
uv run pytest -q tests/test_evaluation.py
uv run python -m scripts.eval.run --tune
uv run python -m scripts.eval.run --runs 3 --details --save ../docs/benchmarks/week6-repeat.json
```

The reranker experiment cannot be repeated with the current code, because that code was removed. To try it
again, rebuild it from the configuration above and compare with the saved files.

## Earlier results, kept as a record

- [week6-baseline-final.json](week6-baseline-final.json): the approved vector-only baseline, on the same dataset.
- [week6-baseline.json](week6-baseline.json): the first baseline, on dataset `7561f2ce8561`, before the manual
  review. Not comparable: 12 questions were worded differently.
