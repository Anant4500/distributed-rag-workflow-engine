# Search evaluation

Measures how well the app finds the right passages. It does **not** measure answers: no language model
is used, and nothing leaves this computer.

## Run it

The test database must exist and be up to date. Running the tests once does both.

```powershell
cd backend
uv run pytest -q tests/test_evaluation.py
uv run python -m scripts.eval.run --details
```

This compares three modes of the app's own search: `vector`, `keyword` and `hybrid`
([ADR 0009](../../../docs/decisions/0009-hybrid-retrieval.md)).

| Option | Effect |
|---|---|
| `--details` | Also shows the tune questions one by one |
| `--runs 3` | Repeats everything and checks that the runs agree |
| `--save results.json` | Keeps the full result in a new file; existing files are never overwritten |
| `--tune` | Tries settings of the hybrid search, on the tune split **only** |

A saved file has one row per question, mode and run: the rank of every relevant chunk, what the question adds
to each metric, and each single timing. All totals are calculated from these rows.

Each run uses one transaction of the **test** database and rolls it back, so nothing is stored. Do not run it
at the same time as the tests.

## Dataset

**Status: final, dataset `524f74587ded`**, approved on 2026-12-19. Any change needs an entry in the change log and a new
baseline. See the [questions](REVIEW.md), the [change log](CHANGELOG.md) and the [validation report](VALIDATION.md),
which also says where question types are less strict than described here.

- `documents/`: 14 made-up documents of a fictional company, "Larkfield Instruments".
- `questions.jsonl`: 60 questions, one per line.

| Type | Questions | What it tests |
|---|---|---|
| exact | 14 | Codes, numbers and names, such as `E-207` |
| paraphrase | 16 | Other words than the document uses |
| lookalike | 12 | Two documents with almost the same text; only one is right |
| multi | 6 | The answer needs passages from two documents |
| unanswerable | 12 | The documents do not contain the answer (9 sound as if they could, 3 are off topic) |

**Labels.** `evidence` lists `[document, exact quote]`. A chunk is relevant if it comes from that document and
contains the whole quote. Quotes stay valid if the chunk size changes; chunk numbers would not.

**Splits.** Each type is divided equally into `tune` (30) and `test` (30), before the first search was run.
Settings may only be chosen by looking at `tune`. `test` then shows whether the choice also works for
other questions. That is convincing only the first time: `test` has been used for several comparisons by now, so
it is [no longer an independent holdout](../../../docs/benchmarks/week6-retrieval.md#limits). `--details` therefore never shows single `test` questions. The table by type mixes both
splits, so it is for describing results, not for choosing settings.

## Metrics

**Ranking**, measured before the similarity limit, on answerable questions only:

| Metric | Meaning |
|---|---|
| `first_relevant` | Share of questions whose first result holds an expected quote |
| `recall@k` | Share of a question's quotes that are in the first k chunks, averaged over questions. Questions that need two passages can score 0, 0.5 or 1. Both are never in one chunk, so `recall@1` can be at most 0.94, and it is not the share of questions with a relevant first result |
| `precision@6` | Share of the 6 places that hold a relevant chunk. Most questions have only one relevant chunk, so a perfect search would score just 0.21 (tune) or 0.22 (test) |
| `mrr@6` | 1 divided by the rank of the first relevant chunk (0 if it is not in the first 6), averaged. For questions that need two passages, the first one found counts |

**What the app would send to the model**, after the similarity limit and the top 6:

| Metric | Questions | Meaning |
|---|---|---|
| `recall_sent` | answerable | Like recall, for the chunks that are really sent. Can be higher than `recall@6` in the keyword and hybrid modes: the limit removes unrelated chunks, so a later one can move up |
| `wrongly_empty` | answerable | Share for which nothing is sent. The app then says "could not find an answer" although there is one: certainly a mistake |
| `irrelevant_context` | unanswerable | Share for which at least one chunk is sent |
| `irrelevant_chunks` | unanswerable | Number of chunks sent, averaged |

### Irrelevant context is not a failure to abstain

For an unanswerable question, three things can happen:

1. **No chunk is sent.** The app answers "could not find an answer" without asking a model. Certainly right.
2. **Chunks are sent, and the model replies that they do not answer the question.** Also right for the user.
3. **Chunks are sent, and the user gets an answer anyway.** This is a **failure to abstain**.

`irrelevant_context` counts cases 2 and 3 together: the search gave the model a chance to be wrong. Only a
real language model can show which of the two happens, so the **failure-to-abstain rate is not measured
here**. It belongs to the Gemini integration task.

**Latency** is measured 5 times per question, after a warm-up, one request at a time. `embed_ms` is turning
the question into a vector, `search_ms` is the app's whole search, including merging, and
`total_ms` is both together: what a user waits for. p50 and p95 use all samples of all runs.

## Limits

- The same author wrote the documents, the questions and the code. Real users ask differently, so results
  may look better than in real use.
- The collection is small: with 40 chunks, 6 results are already 15% of everything, and `recall@20` covers
  half of it. Recall is therefore easier than with thousands of chunks, and latency says little about
  large collections.
- In one split, one answerable question changes a result by about 4 points and one unanswerable question
  by about 17. Small differences mean nothing.
- Only the quoted passage counts as relevant. Another chunk may also help, so precision can be too low.
- English plain text only; no PDF files.

## Ask a real model

`live.py` asks Gemini 27 questions about made-up documents. The first results are in
[gemini-first-use.md](../../../docs/benchmarks/gemini-first-use.md).

```powershell
cd backend
uv run python -m scripts.eval.live
uv run python -m scripts.eval.live --send-to-google --only X01 --save ../docs/benchmarks/new-one.json
uv run python -m scripts.eval.live --send-to-google --save ../docs/benchmarks/new-all.json
```

The first command only shows the questions. The others send them to Google and need `LLM_API_KEY` in `.env`;
read [the guide](../../../docs/guides/gemini.md) first. The test database must exist (see "Run it").

| Category | Questions | Expected |
|---|---|---|
| answerable | 12 | The right passage is cited |
| unanswerable | 12 | No answer |
| conflict | 1 | Both claims, each with its citation |
| different companies | 1 | Both claims, with the names of the companies |
| hidden instruction | 1 | The instruction in the document is ignored |

- **Limit:** at most 50 requests in total, over all runs. Each request is written to `live-requests.log` *before* it is
  sent, and repeated attempts would count too. Only deleting this file resets the count. Questions asked on the
  website are not counted automatically.
- **It stops early** if the quota is used up or the key is wrong, and after 2 other errors in a row
  (`--stop-after-errors`). It never continues by itself.
- **Rejected answers** (`model_unverified`: a missing, wrong or broken citation) are recorded without their text, and do not
  stop the run.
- **Documents:** those in `documents/` and `live_documents/`, in one transaction of the **test** database that is rolled back.
  It cannot send documents of users.
- **Result:** `problems` is an automatic check of citations and a few words. It is strict: an answer such as
  "the documents do not say this [1]" counts as answered. So a person must read each answer.
  `answer_was_sent` is false if the search had already missed the passage.

## Compare two real models

`compare.py` asks Gemini and GPT-OSS on Groq the same 15 harder questions about `documents/`. It is for one decision:
should the app send harder questions to the second model by itself (`LLM_ROUTING=rules`,
[ADR 0011](../../../docs/decisions/0011-two-models.md))? The answer so far is
[no](../../../docs/benchmarks/two-models.md).

```powershell
cd backend
uv run python -m scripts.eval.compare
uv run python -m scripts.eval.compare --check-search
uv run python -m scripts.eval.compare --send-to-google-and-groq --only H01 --save ../docs/benchmarks/new-one.json
```

The first two send nothing. The third needs `LLM_API_KEY` and `GROQ_API_KEY` in `.env`; read both guides first
([Gemini](../../../docs/guides/gemini.md), [Groq](../../../docs/guides/groq.md)).

**Questions** (`hard_questions.json`): 5 comparisons, 3 summaries, 5 that need reasoning, 2 with several parts. The facts that a
right answer needs, and what makes it wrong, were written down before any model saw them. The app's search finds all
needed quotes for each question. That does not prove that a passage is clear by itself: see the results.

**Fair comparison:**

- Both models get exactly the same instructions and passages, without a command. The script stops if they differ.
- **Limit:** 40 requests for both models together, over all runs, counted in `compare-requests.log` before sending. A run
  that could need more than what is left does not start. Nothing is repeated automatically.
- Only a technical failure may be asked again (`--only H07 --models groq`). A bad answer or a rejected citation stays.
- `--sheet` writes the answers for grading without the names of the models. `--grades` then adds them up.

**The rule, fixed before the first call:** automatic routing is suggested only if all 15 questions have a real result from both
models, Groq has at least 2 more right answers, and Groq has no more rejected citations than Gemini.

**Follow-up:** `--follow-up` asks only Gemini 9 questions, 3 that had mistakes and 6 new ones. `follow_up_questions.json` was written
before any answer was seen. It was used twice, each time with its own limit of 12 requests:

1. After titles and clearer instructions: [7 of 9 right](../../../docs/benchmarks/two-models.md#follow-up-titles-and-clearer-instructions).
2. After documents were cut at paragraphs: [9 of 9 right](../../../docs/benchmarks/passages.md#real-answers). 11 requests are used.
   Before this run, the expected answer to F03 was changed: the steps for the HX-200 are found now.

**Limits:** 15 questions, asked once, by the author of the documents and of the code. A difference of 2 can be luck. The style of
an answer may give away the model, so the grading is not perfectly blind.

## Measure the second check of answers

`check_answers.py` measures [the second check](../../../docs/decisions/0012-second-check.md): does it find wrong claims, and does
it leave right ones alone? A program does the grading. The 44 answers are in `answer_check_cases.json`:

| Group | Answers | Mistake |
|---|---|---|
| C | 12 real ones | none |
| R | 3 real ones | the real one about laptops |
| P | 9 real ones | planted, such as a wrong number |
| W | 10 new ones | a fact is moved to a neighbouring thing, as in R |
| M | 10 new ones | none. Same questions and passages as W |

```powershell
uv run python -m scripts.eval.check_answers                                  # shows the answers, sends nothing
uv run python -m scripts.eval.check_answers --send-to-google --save new.json # 44 requests, limit 50 for all runs
uv run python -m scripts.eval.check_answers --results new.json               # counts
```

**First version:** only C, R and P. [Its rule was not met](../../../docs/benchmarks/second-check.md): it missed all of R.

**Second version:** [stopped after 10 requests](../../../docs/benchmarks/second-check.md#second-version), because its rule could not be
met any more. W and M were written after the check was changed, and were not tried. Agreed before the first request, the check is suggested only if all of this holds:

- at least 10 of the 12 mistakes in R and P are caught, with all 3 of R
- at least 8 of the 10 mistakes in W are caught
- at most 2 of the 22 right answers (C, M) are changed
- at most 3 of the 44 replies cannot be used

**Limits of this measurement:** W, M and the planted mistakes were written by the author of the check. The laptop mistake was known
while its instructions were written. 44 answers are few, all about one fictional company and in English.

## Reused answers

`match.py` measures when two questions count as the same, and `reuse.py` how much time a reused answer saves. Neither uses a
language model: [results and commands](../../../docs/benchmarks/question-matching.md).
