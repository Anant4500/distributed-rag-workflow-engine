# ADR 0008 — Answering questions: provider, consent, retrieval and grounding

- Status: accepted
- Date: 2026-12-19 (corrected the same day after two reviews: evidence about the vector index, consent
  re-check, citation format, meaning of the timeout)

## Provider

- The app talks to an `LLMProvider` (`backend/app/llm/`): send a prompt, get text and token counts.
  Adapters: `fake` (default, offline) and `gemini`. Groq, Anthropic or OpenAI need one new file.
- Chosen by `LLM_PROVIDER`, `LLM_MODEL` and `LLM_API_KEY`. One model, no routing.
- Gemini is called over plain HTTPS with `httpx`. A failed call is never repeated automatically and
  there is no fallback to another model or plan, so the app cannot cause surprise costs by itself.
- Tests always use fakes; the Gemini adapter is tested against simulated responses.

## Consent: "Allow external AI"

Text sent to a free tier may be used by the provider and read by people. So a document's text leaves
our servers only with consent:

- `documents.external_ai_allowed` is **false** for every existing and new document. It cannot be set
  while uploading.
- Only owners and admins can change it, even for a member's own upload. The route and the service
  both check this. Every change is in the audit log.
- With any external provider, free or paid, `retrieval.py` searches only allowed documents.
- Consent can change after that search. So it is read again, in a new transaction, right before the
  prompt is built. Passages of documents that were withdrawn or deleted are dropped, and the rest are
  numbered again. `grounding.py` then stops if a passage is marked as not allowed; that check uses the
  value from the search and only guards against mistakes in our code.
- If no allowed passage is left, nothing is sent, not even the question.
- Prompts contain no names, emails, filenames or organization names.
- Earlier messages are not sent: they may quote a document whose consent was withdrawn since.

**What this cannot do:** recognise confidential text. A wrongly allowed document, or private details
typed into a question, will be sent. The UI warns about both. Withdrawing consent does not recall
what was already sent, and old answers in chats may still quote the document.

**Remaining window:** the second read sees every withdrawal committed before it starts. One committed
later, while the request is being built, the connection opened or the data sent, does not stop that
request. Closing this would mean locking the documents during the model call: withdrawing consent
would then wait for the model, and every question would hold a database connection. We chose not to:
withdrawing consent never waits for a model call, and counts from the next question.

**About the timeout:** `LLM_TIMEOUT_SECONDS` (45) is not a limit for the whole request. `httpx` applies it
separately to opening the connection, to sending, and to each wait for more data, so a call can take
longer than 45 seconds in total. There is no overall limit yet.

## Retrieval

Keyword search and the merge of both rankings came later: [ADR 0009](0009-hybrid-retrieval.md).

- The question is embedded with the same local model as the documents, then compared (cosine) with
  **every permitted chunk of the organization**. The best 6 are used.
- Why not the vector (HNSW) index? It covers all tenants and is approximate, and PostgreSQL decides
  for each query whether to use it. Exact search gives the same result whatever it decides. The
  evidence is below.
- Comparing all took a median of 12 ms for 5,000 chunks and 54 ms for 25,000 (random vectors, realistic
  texts, one developer laptop, search only). **Corrected in Week 6:** an earlier version said 7 and 16 ms.
  Those tests used one-word texts; with realistic ones PostgreSQL has to read the vectors from a separate
  place. **All four are one-time measurements:** the raw timings were not kept, and this repository has no
  script to repeat them. The index stays in the schema, unused, until the benchmarks decide
  about it.
- Chunks below a similarity of 0.5 are dropped. In a small check (8 passages, 20 questions), the
  right passage scored 0.54-0.80. Unrelated questions mostly stayed below 0.5, but near misses
  ("parental leave policy") reached 0.56. So this only removes the obvious cases; the model must
  still be able to say "not found". The Week 6 evaluation confirms it: 10 of 12 questions without an
  answer still get at least one passage.

### Evidence about the vector index, and its limits

"Forced" means that we switched off PostgreSQL's other plans (`enable_seqscan`, `enable_bitmapscan`,
`enable_sort`) to make it use the index. That shows what can happen **when** the index is used, not how
often PostgreSQL would choose it.

| Experiment | Index forced | Result |
|---|---|---|
| Small tenant: 3 relevant chunks next to 500 closer ones of another tenant | Yes | 0 of 3 found, also with both modes of pgvector's iterative scan |
| The same data | No: PostgreSQL sorted instead | 3 of 3 found (one run) |
| Ranking: "How much holiday do I have?" with one sentence about vacation and one about a coffee machine | Yes | The coffee machine came first in 24 of 24 tries |
| The same two sentences | No: PostgreSQL did not use the index | The vacation sentence came first in 5 of 5 tries |

- **Small tenant.** This is the main reason for exact search. The filter by organization runs after the
  index has returned its candidates, and those all belonged to the large tenant. We have not seen it
  happen with a plan that PostgreSQL chose itself, and did not test larger tables, where it is more
  likely to choose the index. `test_small_tenant_is_found_behind_a_large_one` keeps the forced setup and
  checks that our search finds all 3.
- **Ranking.** Each of the 24 tries deleted and inserted the same two sentences again. In 12 of them, 500
  rows of another tenant had been inserted and deleted just before; in the other 12, none. The result
  was the same, so this experiment does not show that those deleted rows were the cause. These are
  repeats of one case, not 24 independent observations, and say nothing about how often the index ranks
  wrongly. Why it did here is unknown.
- **One unexplained failure.** During Week 5, a test with these two sentences and a plain
  `ORDER BY embedding <=> ... LIMIT 1` got the coffee machine once in a full test run, without forcing.
  Its query plan was not recorded. The index may be the cause, but that is **not confirmed**. The test
  now uses the app's own exact search.

## Grounding

- Instructions are separate from the data. Question and sources are JSON, so a document cannot
  pretend to end its own source. The model has no tools.
- **Citation format: single numbers only.** `[1]`, `[2][3]`, `[1, 2]` and `【1】` are citations; they are
  stored as `[1][2]`. Numbers of sources that were not given are removed. An answer without a valid
  citation is replaced by "I could not find an answer".
- **Ranges are ordinary text.** `[1-3]` and `[2020-2021]` stay exactly as written and never count, even if
  all those sources exist. The prompt tells the model not to cite with ranges. If it does so anyway and
  cites nothing else, the answer is not shown.
- **A citation is not proof.** The check sees that the source exists, not that it supports the sentence,
  and one valid citation is enough for a whole answer. Readers have to open the source to check.
- **Why no ranges:** we tried them during review, before merging. First, a range was cut down to the
  sources that exist, so "Valid for [1-12] months" counted as three citations and `[24-48]` was deleted
  from answers. Then both ends had to exist, but "It takes [1-3] days" still counted with three sources.
  "It takes [1-3]." and "See [1-3]." have the same form, so no rule about the text can separate them
  reliably. The cost: a correct answer that cites only with a range is not shown. We do not know yet
  how often a real model does that.
- **Still ambiguous:** single numbers. With three sources, "[1] day" and "[1, 3] days" are read as
  citations, and `[12]` is removed. A bracket with only numbers of four or more digits, like `[2020]`, is
  left alone.
- Prompt injection is limited, not solved: a malicious document can still make an answer wrong.

## Usage

`usage_logs` records provider, model, tokens, time, outcome and the chunks used, never the question or
answer. Token counts come only from the provider (empty if not reported). Cost is an **estimate** at
the configured prices; on a free tier nothing is charged.

## Embeddings

| `EMBEDDING_MODEL` | Dimensions | Languages | Status |
|---|---|---|---|
| `BAAI/bge-small-en-v1.5` | 384 | English | Default, tested |
| `sentence-transformers/all-MiniLM-L6-v2` | 384 | English | Not tested here |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | Many | Not tested here |

All are Sentence Transformers models, run with `fastembed` (no PyTorch). Search ignores chunks of
other models, so a change means rebuilding the image, processing all documents again and measuring
the similarity limit again. The database column holds 384 numbers; other sizes need a migration.

## Known limits

- No follow-up questions ("and for part-time staff?"), because earlier messages are not sent.
- No rate limit per user yet (Week 10). One user can use up the provider's quota for everyone.
- Answers appear all at once, not word by word.
