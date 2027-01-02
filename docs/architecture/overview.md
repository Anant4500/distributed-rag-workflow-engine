# Architecture overview

> Living document. Updated at the end of each milestone. Current state: **M9 — Security**, and after
> that the [login system](../login-system.md), a new design and [emails](../decisions/0017-emails.md).
> Questions with citations (M4), search and its evaluation (M5) and Gemini (M5b) are complete. M6 added reused answers,
> commands, a backup model and better passages. A reranker, automatic choosing between models and a second check of answers were
> measured and are not used. M7 added the dashboard, M8 three workflows, M9 limits, budgets and [more attack tests](../security.md). Deployment is still open.

## Components

```
                React + TypeScript UI (Vite)          container: frontend (sign-in, joining, documents, chat, workflows, members, analytics, status)
                            |
                            v
                   FastAPI REST API  (backend/app)     container: api
              /            |              \
             v             v               v
     PostgreSQL 17     Redis 7         MinIO (S3 API)
     + pgvector        |  db0 cache    private bucket "documents"
        ^              |  db1 broker
        |              v
        |        Celery workers (backend/worker)       containers: worker (documents), workflow-worker,
        |              |                                         email-worker -> mail server (locally: mailpit)
        +--------------+  (same code, same DB role; only api and workflow-worker have the AI key,
                           and only email-worker has the password of the mail server)
```

| Container | Image | Purpose | Port (host, localhost only) |
|---|---|---|---|
| `postgres` | `pgvector/pgvector:pg17` | Relational data + vectors | 5432 |
| `redis` | `redis:7-alpine` | Answer cache ([ADR 0010](../decisions/0010-answer-cache.md)), Celery broker/results, request limits ([ADR 0015](../decisions/0015-limits-and-safe-settings.md)) | 6379 |
| `minio` | `cgr.dev/chainguard/minio` | S3-compatible private object storage | 9000 (API), 9001 (console) |
| `migrate` | backend image | One-shot: `alembic upgrade head` + create bucket, then exits | — |
| `api` | backend image | FastAPI via uvicorn | 8000 |
| `worker` | backend image | Celery worker for uploaded documents, without any AI key; also starts the three 30-second sweeps | — |
| `workflow-worker` | backend image | Celery worker for workflows ([ADR 0014](../decisions/0014-controlled-workflows.md)) | — |
| `email-worker` | backend image | Celery worker that sends emails ([ADR 0017](../decisions/0017-emails.md)) | — |
| `mailpit` | `axllent/mailpit` | Test mailbox for development. It accepts every email and passes none on | 8025 (web page), 1025 (SMTP) |
| `frontend` | `node:24-alpine` | Vite dev server; proxies `/api`, `/health`, `/ready` to `api` | 5173 |

Startup order is enforced by Compose:
`postgres, redis (healthy) + minio (started) → migrate (completed) → api, worker, workflow-worker, email-worker`.

The official `minio/minio` image stopped being published in 2025, so we use Chainguard's build of
MinIO (same server, rebuilt regularly, non-root, no shell). Because it has no shell or `mc`,
it has no container healthcheck; instead `migrate` retries the bucket setup with backoff until
the S3 API answers. In AWS this could be replaced by a private S3 bucket.

This is the development version. Online, only one web server can be reached from outside: [ADR 0019](../decisions/0019-one-server.md).

## Request flow (today)

1. A request enters `RequestContextMiddleware` (`backend/app/core/middleware.py`).
   It takes a safe `X-Request-ID` from the client or generates one, stores it in a context
   variable and returns it in the response header.
2. Every log line written while handling the request includes that `correlation_id`, so all logs
   for one request can be found together. Worker logs use the Celery task ID the same way.
3. After the response, one structured `request` log line is written with method, path, status and
   duration. Query strings are deliberately not logged (they may contain sensitive values).

## Who is calling, and for which tenant?

1. The browser sends `Authorization: Bearer <access token>`. The token only identifies the user.
2. `get_org_context` (`backend/app/security/dependencies.py`) looks up that user's active membership
   of the organization in the URL. No membership: 404.
3. The verified organization is stored in a transaction-local PostgreSQL setting, and row-level
   security limits every query to it.
4. `require_role` checks owner > admin > editor > member for protected actions ([ADR 0018](../decisions/0018-editor-role.md)).
5. Actions that cost something (questions, uploads, workflows, ...) are counted per person in Redis. Without
   signing in, wrong passwords and new accounts are counted per internet address. Above a limit: 429.
6. Before a request to a real AI model, the budget of the organization is counted in PostgreSQL.

Details: [ADR 0004](../decisions/0004-authentication-tokens.md) (tokens) and
[ADR 0005](../decisions/0005-tenant-context-and-rls.md) (tenant isolation).

| Table | Scope | Protected by RLS |
|---|---|---|
| `users`, `refresh_tokens`, `account_links` | Global identity | No (see ADR 0005) |
| `emails` | Tenant, or one person if it is about their account | Yes |
| `organizations`, `memberships`, `audit_logs`, `documents`, `ingestion_jobs`, `document_chunks`, `usage_logs`, `workflow_steps`, `invitations` | Tenant | Yes |
| `join_requests` | Tenant, and each person their own | Yes |
| `conversations`, `messages`, `workflow_runs` | Tenant **and** user: private to the person who made them | Yes |

People become members with an invitation link and the organization ID, or with the ID and the approval of an owner or admin:
[Login system](../login-system.md), [ADR 0016](../decisions/0016-joining.md). Before that, they confirm their email address.

## Uploading and downloading a document

```
Upload:    browser -> size limit -> membership -> content checks -> row -> private bucket -> commit
Download:  browser -> membership -> signed link (60 s) -> browser fetches the file from storage
```

The database stores metadata, object storage the bytes. Reasons and failure handling:
[ADR 0006](../decisions/0006-document-storage.md).

## Processing a document

```
uploaded -> processing -> ready
                |-------> failed (reason shown; "Retry" creates a new job)
```

The upload request stores the file and a job, then returns. A worker extracts the text, splits it
into chunks of whole paragraphs, computes an embedding for each (from the document's title and the text), and saves everything in one transaction. Duplicate
messages, crashes and retries: [ADR 0007](../decisions/0007-async-ingestion.md).

## Answering a question

```
question -> take off a command such as /compare
         -> same question answered before, and nothing changed since? reuse that answer (no model)
         -> embed locally -> compare with this organization's chunks
         -> external provider? only documents with "Allow external AI"
         -> nothing relevant, or no document allowed: the user reads which (nothing is sent)
         -> prompt (sources as JSON) -> model -> check citations -> store answer + usage
            ANSWER_CHECK=on? the same model judges each statement; those without support are left out
            model busy, too slow or down? read consent again, then ask the other model once
```

Provider choice, consent, search and limits: [ADR 0008](../decisions/0008-rag-and-llm-provider.md).
Optional keyword search, merged with vector search (`RETRIEVAL_MODE=hybrid`):
[ADR 0009](../decisions/0009-hybrid-retrieval.md). Reused answers: [ADR 0010](../decisions/0010-answer-cache.md).
Commands and a second model, which is off by default: [ADR 0011](../decisions/0011-two-models.md).
The second check, also off by default: [ADR 0012](../decisions/0012-second-check.md).

## Workflows

```
start -> may this person use every document? -> row in workflow_runs -> queue "workflows" -> workflow-worker
each step -> run still wanted? still a member? within the limits? -> row in workflow_steps (no text)
each AI request -> documents and consent checked again -> model -> check citations
page -> asks every second how far it is -> result with sources
```

Summarize and compare read whole documents, a report searches several times. The steps are fixed in our code; the model only writes
text: [ADR 0014](../decisions/0014-controlled-workflows.md).

## Emails

```
request -> row in emails (no text, no link), in the same transaction -> queue "emails" -> email-worker
email-worker -> claim -> make a new link, store its hash -> mail server -> "sent"
mail server not reachable? again after about 30 s, 2, 8 and 32 min
```

"Forgot password", confirming an address, invitations and notices: [ADR 0017](../decisions/0017-emails.md).

## Dashboard

```
usage_logs, workflow_steps, ingestion_jobs -> owner or admin? -> only this organization's rows (RLS) -> numbers of 7, 30 or 90 days
```

Nothing is counted in advance: each visit calculates the numbers from the rows that questions, workflows and jobs leave behind. What each number means:
[ADR 0013](../decisions/0013-dashboard-numbers.md).

## Health vs readiness

| Endpoint | Question it answers | Touches dependencies? |
|---|---|---|
| `GET /health` | "Is the API process alive?" | No — must stay fast and never fail because of Postgres/Redis |
| `GET /ready` | "Can this instance serve real traffic?" | Yes — checks Postgres, Redis and the storage bucket in parallel with 2 s timeouts; returns 503 if any fails |

A load balancer restarts containers that fail `/health` and stops sending traffic to ones that fail
`/ready`. Mixing them up causes restart loops whenever the database blips.

Readiness errors only report the exception *type* (for example `OperationalError`), never the
message, because messages can contain hostnames or credentials.

## Database roles

See [ADR 0003](../decisions/0003-database-roles.md). The API and worker connect as `app_user`,
which cannot bypass row-level security and cannot change the schema.

## Decisions

- [ADR 0001 — Modular monolith with a separately running worker](../decisions/0001-modular-monolith-and-shared-image.md)
- [ADR 0002 — Synchronous database access](../decisions/0002-synchronous-database-access.md)
- [ADR 0003 — Separate database roles](../decisions/0003-database-roles.md)
- [ADR 0004 — Authentication tokens](../decisions/0004-authentication-tokens.md)
- [ADR 0005 — Tenant context and row-level security](../decisions/0005-tenant-context-and-rls.md)
- [ADR 0006 — Document storage](../decisions/0006-document-storage.md)
- [ADR 0007 — Asynchronous ingestion](../decisions/0007-async-ingestion.md)
- [ADR 0008 — Answering questions](../decisions/0008-rag-and-llm-provider.md)
- [ADR 0009 — Keyword and hybrid search](../decisions/0009-hybrid-retrieval.md)
- [ADR 0010 — Reusing answers](../decisions/0010-answer-cache.md)
- [ADR 0011 — Two models](../decisions/0011-two-models.md)
- [ADR 0012 — A second check of each answer](../decisions/0012-second-check.md)
- [ADR 0013 — The numbers of the dashboard](../decisions/0013-dashboard-numbers.md)
- [ADR 0014 — Controlled workflows](../decisions/0014-controlled-workflows.md)
- [ADR 0015 — Limits, budgets and safe settings](../decisions/0015-limits-and-safe-settings.md)
- [ADR 0016 — How people join an organization](../decisions/0016-joining.md)
- [ADR 0017 — Emails](../decisions/0017-emails.md)
- [ADR 0018 — The Editor role](../decisions/0018-editor-role.md)
- [ADR 0019 — One server](../decisions/0019-one-server.md)
