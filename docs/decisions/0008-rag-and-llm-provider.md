# ADR 0008 — Answering questions: provider, consent, retrieval and grounding

- Status: accepted
- Date: 2026-12-19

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
- With any external provider, free or paid, `retrieval.py` selects only allowed documents.
  `grounding.py` checks again right before the prompt is built and stops if one slipped through.
- If no allowed passage fits, nothing is sent, not even the question.
- Prompts contain no names, emails, filenames or organization names.
- Earlier messages are not sent: they may quote a document whose consent was withdrawn since.

**What this cannot do:** recognise confidential text. A wrongly allowed document, or private details
typed into a question, will be sent. The UI warns about both. Withdrawing consent does not recall
what was already sent.

## Retrieval

- The question is embedded with the same local model as the documents, then compared (cosine) with
  **every permitted chunk of the organization**. The best 6 are used.
- Why not the vector (HNSW) index? It covers all tenants and is approximate. In a test with 500
  near-identical chunks of one tenant, another tenant's 3 relevant chunks were not found at all,
  even with pgvector's iterative scan. In a test table after many inserts and deletes, the index also
  ranked a sentence about a coffee machine above the one about vacation days for a holiday question, in
  24 of 24 tries. Comparing all took a median of 7 ms for 5,000 chunks and
  16 ms for 25,000 (random vectors, one developer laptop, search only). The index stays in the
  schema, unused, until the benchmarks decide about it.
- Chunks below a similarity of 0.5 are dropped. In a small check (8 passages, 20 questions), the
  right passage scored 0.54-0.80. Unrelated questions mostly stayed below 0.5, but near misses
  ("parental leave policy") reached 0.56. So this only removes the obvious cases; the model must
  still be able to say "not found". The Week 6 evaluation set will test this value properly.

## Grounding

- Instructions are separate from the data. Question and sources are JSON, so a document cannot
  pretend to end its own source. The model has no tools.
- Citations of sources that were not given are removed. An answer without a valid citation is
  replaced by "I could not find an answer". This proves that a source exists, **not** that it
  supports the sentence; readers can open it to check.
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
