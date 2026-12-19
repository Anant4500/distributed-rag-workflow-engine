# ADR 0007 — Asynchronous ingestion

- Status: accepted
- Date: 2026-12-19

## Context

Extracting, chunking and embedding a document can take minutes, so an upload must not wait for it.
But queues lose messages and deliver them twice, and workers crash. None of that may lose a
document, duplicate its chunks, or leave it "processing" forever.

## Decision

**PostgreSQL is the source of truth; Redis only carries the message "look at job X".**

```
upload:  row + job (one transaction) -> message -> worker claims job
worker:  extract -> chunk -> embed -> replace chunks + mark ready (one transaction)
sweep (every 30 s): resend unfinished jobs whose due_at has passed
```

| Problem | Answer |
|---|---|
| Redis is down, or loses a message | The job row exists; the sweep sends it again |
| Message delivered twice | Only a `queued` job can be claimed; the second delivery stops |
| Worker dies | It stops renewing `due_at` (every 20 s, 2 min allowed); the sweep requeues the job |
| "Dead" worker wakes up after being replaced | Its attempt number is outdated, so it may not save |
| Temporary error (storage down) | Retry after about 30 s, then 2 min; then `failed` |
| The document is the problem (password, scan, damaged) | `failed` at once, with a clear reason |
| A document keeps killing workers | Given up after 3 attempts |
| Two people click "Retry" | A partial unique index allows one unfinished job per document |

`due_at` covers lost messages, retries and dead workers with a single mechanism.

## Text and embeddings

- Chunks have up to 1,000 characters with 150 overlap, cut at paragraphs, lines or sentences where
  possible. A chunk never spans two pages, so a citation can name the exact page.
- The model reads at most 512 tokens and ignores the rest. 1,000 characters of English prose
  measured 188 tokens, but Hindi 671 and dense numbers 552, so the chunker counts real tokens and
  makes such chunks smaller.
- Embeddings: `BAAI/bge-small-en-v1.5` (384 dimensions, MIT license) through `fastembed`, on the
  CPU. No cost, and documents never leave our servers. The model is part of the Docker image.
- `documents.index_version` records the model and chunker, to find outdated documents after a change.

## Tenant isolation in the worker

- A job runs in `tenant_session(organization_id)`, so RLS applies. A message naming the wrong
  organization finds nothing.
- Chunks and jobs reference `(organization_id, document_id)` together, so a row cannot name one
  tenant and point to another's document.
- The sweep must see all tenants. Instead of giving the worker more rights, one
  `SECURITY DEFINER` function requeues overdue jobs and returns only their IDs.

## Known limits

- The model is trained on English. Other languages are stored, but search quality will be poor.
- Scanned PDFs need OCR, which is not included.
- pypdf reads plain text: tables and columns may come out in a confusing order.
- Documents over 5,000 chunks are refused.
- A crashed worker's document waits up to about 2.5 minutes before it continues.

## Alternatives

- *Celery's own retries:* simpler, but they live in Redis and disappear with it.
- *FastAPI background tasks:* lost on every restart, and heavy work would slow down the API.
- *Hosted embedding APIs:* better quality, but cost money and send documents to a third party.
