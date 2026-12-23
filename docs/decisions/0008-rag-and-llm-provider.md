# ADR 0008 — Answering questions: provider, consent, retrieval and grounding

- Status: accepted
- Date: 2026-12-19 (corrected the same day after two reviews: evidence about the vector index, consent
  re-check, citation format, meaning of the timeout). 2026-12-20: limit for the whole call, thinking
  level, rules for sources that disagree, answers with a bad citation are rejected,
  first real calls and `gemini-3.5-flash-lite` as default model. 2026-12-21: Groq adapter

## Provider

- The app talks to an `LLMProvider` (`backend/app/llm/`): send a prompt, get text and token counts.
  Adapters: `fake` (default, offline), `gemini` and `groq`. Anthropic or OpenAI need one new file. The network code
  (one limit for the whole call, no repeats, safe error codes) is shared in `http.py`.
- `groq` runs the open model GPT-OSS 120B. First real calls: [results](../benchmarks/two-models.md). It has its
  own key and model (`GROQ_API_KEY`, `GROQ_MODEL`), so a key never goes to the other company. Its reasoning is not requested,
  and an answer that contains it anyway is rejected. It may cite with line numbers (`1†L3`); we never number lines, so
  such an answer is rejected like any other bad citation.
- Chosen by `LLM_PROVIDER`. `LLM_MODEL` and `LLM_API_KEY` belong to Gemini. A second model is
  possible, but off by default: [ADR 0011](0011-two-models.md).
- **Default model: `gemini-3.5-flash-lite`** (since 2026-12-20). On the free tier, 4 of 8 calls to `gemini-3.8-flash` failed and its
  replies took 28 to 59 seconds. Of 37 calls to the smaller model 1 failed, and replies took 0.7 to 4.7 seconds. It once said
  "not found" although it had the passage. These are few calls, and mostly different questions:
  [results and limits](../benchmarks/gemini-first-use.md).
- Both are called over plain HTTPS with `httpx`. A failed call is never repeated on the same
  model, and the app never switches to a paid plan. Only if a second model is set up does it get one try (ADR 0011).
- Tests always use fakes; the real adapters are tested against simulated responses. `conftest.py` protects
  this twice: it removes the keys and selects `fake`, and it stops the adapters from contacting any other
  computer.
- `LLM_THINKING_LEVEL` is `low`, `medium` or `high`; other values stop the app at startup. We begin with `low`:
  Google suggests it for fast chat, and thinking uses up the tokens of the answer. Only `low` was used with real calls, so we
  do not know whether more would help.
- An answer that is empty, cut off, blocked or unreadable is an error. It is never shown, stored or reported
  as "not found".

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
- If there is no answer, the user reads why. Three texts: no document may be sent, so none was searched; the searched
  documents have no answer; or they have none, and N other documents were left out. The app never says that the answer
  *is* in a document that was left out, because it has not looked. Every member can see the list of documents, so the
  number reveals nothing new.
- Each passage is sent with the title of its document (2026-12-21), because only a document's first passage contains it. In a
  test, a rule about sick pay did not say for which country it was. The title is the first line of the text, if it looks
  like one, and never the filename. It is read after the second check of consent.
- One switch covers every external provider. The question that is shown before it is turned on, and the notice in the chat,
  name Google and Groq and say what each does with the texts. When Groq was added, no document in our database was
  allowed, so nobody had agreed to the older text. A new company needs a new text, and existing consent must be asked for
  again.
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

**About the timeout:** `LLM_TIMEOUT_SECONDS` (45, at most 120) limits the whole call: finding the server,
connecting, sending and reading. A timeout of `httpx` alone starts again with each piece of data, so a slow
server could hold a question much longer. To stop a call at any moment, the adapter makes it
asynchronously inside `generate`; the rest of the app stays synchronous ([ADR 0002](0002-synchronous-database-access.md)).
The price is a new connection for every question. After a timeout, Google may still finish and count the request.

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
- **Sources that disagree:** the instructions tell the model to state each claim with its own citation and not
  to choose one. Claims about different companies, places or periods are not a disagreement. The model sees
  only the text of a passage, no filename (see above). If that text does not name its company, the model cannot
  know it, and is told to say that this is unclear. These are instructions, not a guarantee. With
  real calls the model followed them in the one example of each kind that we tried.
- **Citation format: single numbers only.** `[1]`, `[2][3]`, `[1, 2]` and `【1】` are citations; they are
  stored as `[1][2]`.
- **One bad reference rejects the whole answer** (decided 2026-12-20). Before, only the wrong number was removed. Its
  sentence stayed, and nobody could see that it had no source. Now the user gets "could not be verified",
  no message is stored, and the model is not asked again. The usage log keeps the tokens and the code
  `model_unverified`, but not the text. Rejected are:
  - an answer without any citation,
  - a number of a source that was not given, such as `[7]` or `[1, 7]`,
  - ranges and broken references: `[1-3]`, `[1;2]`, `[^1]`, `[]`, `[Source 1]`, `[1`.
- **"Not found" is not an error.** If the answer starts with `NOT_FOUND`, the user reads "I could not find an answer"
  and, if documents were left out, how many.
- **What stays ordinary text:** brackets with letters (`[a-z]`, `[HX-200]`), and those where every number has four or more
  digits (`[2020-2021]`). Round brackets never count as a citation.
- **The price: some good answers are hidden.** "It takes [1-3] days [2]" is rejected, because nothing tells such a
  range from a citation. The instructions tell the model to use square brackets only for citations. In the first
  40 real replies no answer was rejected.
- **A citation is not proof.** The check sees that the source exists, not that it supports the sentence. It also
  cannot tell whether *every* sentence has a citation: one valid citation and no bad one is enough.
  Readers have to open the source to check.
- **Still ambiguous:** with three sources, "[1] day" and "[1, 3] days" are read as citations.
- Prompt injection is limited, not solved: a malicious document can still make an answer wrong.

## Usage

`usage_logs` records provider, model, tokens, time, outcome and the chunks used, never the question or
answer. Token counts come only from the provider (empty if not reported). Cost is an **estimate** at
the configured prices; on a free tier nothing is charged.

## Deleting a chat

Only the person who started a chat can rename or delete it, not even the organization's owner. Deleting is permanent and
removes its messages. The usage log stays, because it contains no text. If a chat is deleted while the model is answering,
the answer is not stored and the user reads "Conversation not found"; the tokens are still logged.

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

- A fact in the middle of a long paragraph can be missed, such as the name of a person: the passage as a whole is then not
  similar enough to the question ([example](../benchmarks/passages.md#the-rule-and-how-it-went)).
- No follow-up questions ("and for part-time staff?"), because earlier messages are not sent.
- Questions per person and AI requests per organization are limited since 2026-12-23: [ADR 0015](0015-limits-and-safe-settings.md).
- Answers appear all at once, not word by word.
