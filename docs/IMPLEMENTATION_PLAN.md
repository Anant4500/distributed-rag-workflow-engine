# Implementation Plan — Distributed Multi-Tenant RAG & Agentic Workflow Engine

> Source of truth for scope: *Distributed_Multi_Tenant_RAG_Project_Execution_Strategy_for_Claude.docx* (the "booklet").
> This file turns the booklet into an ordered build plan: what we build first, how each piece is sliced, and how fast we can go.
> Created 2026-12-19. Update it as milestones close.

---

## Progress

As of 2026-12-24. Everything not listed is still open, and nothing was cut.

| Milestone | State |
|---|---|
| M0-M4 | Done (Weeks 1-5) |
| M5 Hybrid retrieval, evaluation | Done (Week 6). Vector search stays the default, the reranker was rejected |
| M5b Gemini | Done. Off by default |
| M6 Reused answers, second model | Done (Week 7), see the M6 row below |
| M7 Dashboard | Done (Week 8) |
| M8 Controlled workflows | Done (Week 9) |
| M9 Security | Done (Week 10): [risks and tests](security.md) |
| Not in the plan | [Login system](login-system.md), a [new design](design/README.md) with the name Evidoc and browser tests, and [emails](decisions/0017-emails.md) |
| M10 Deployment | Prepared ([guide](guides/going-online.md)), on one server and not with managed services: [ADR 0019](decisions/0019-one-server.md). Not online and not measured yet |
| M11 Docs | Open |

---

## 1. Where we were at the start

| Item | State |
|---|---|
| Repository | Empty scaffold: `README.md`, `LICENSE`, `.gitignore`, one commit (`Initial commit`) on `main` |
| Python | 3.14 on the host. **We will pin Python 3.12 inside Docker** (and via `uv`) because Celery, psycopg, pgvector and parsing libraries are best supported there. |
| Node / npm | v25 / 11 — fine for Vite + React + TypeScript |
| Docker / Compose | 29.8 / v5.5 — fine |
| uv | 0.12 — we use it as the Python package/venv manager |

**Gap vs Week 1:** everything. No backend, frontend, compose file, migrations, or docs yet.

---

## 2. Backend first or frontend first?

**Backend first, with the frontend trailing one slice behind.**

Why:
1. The hardest and most valuable parts of this project — tenant isolation (RLS), async ingestion, retrieval quality — are all backend. They are also on the critical path. If they slip, nothing else matters.
2. The frontend is a thin client over the API. Once an endpoint exists and is tested, the matching UI screen is fast to build — especially since we will **generate the TypeScript API client from FastAPI's OpenAPI schema**, so frontend types never drift from the backend.
3. Security must never depend on the UI. Building and testing the API first (with pytest) proves the rules hold before any screen exists.

How it works in practice — every milestone is a **vertical slice**:

```
backend model + migration → service + API route → pytest (incl. negative/cross-tenant tests)
        → regenerate TS client → UI screen → manual end-to-end check → commit
```

The frontend does **not** wait until the end. A minimal React shell exists from Week 1, and each slice adds its screen as soon as the API is green.

---

## 3. Decisions to confirm before coding

Each has a recommended default. These are the only things that block Week 1–2.

| # | Decision | Recommended default | Why / alternative |
|---|---|---|---|
| D1 | Authentication | **Own JWT auth in FastAPI** (argon2 password hashing, short-lived access token + refresh token in an httpOnly cookie) | Fully explainable in interviews and plugs straight into RLS. Alternative: managed auth (Clerk/Supabase Auth) — faster but less to show and an extra vendor. |
| D2 | LLM provider | **Changed in Week 5: Google Gemini free tier (`gemini-3.5-flash-lite`) behind an `LLMProvider` interface; one model.** Since Week 7, Groq (GPT-OSS 120B) can be added as a backup: [ADR 0011](decisions/0011-two-models.md). A fake provider is the default and is used in all automated tests. Only documents with explicit consent are sent. See [ADR 0008](decisions/0008-rag-and-llm-provider.md). | Anthropic or OpenAI can be added as one adapter each. |
| D3 | Embedding model | **Local, free embeddings via `fastembed` (`BAAI/bge-small-en-v1.5`, 384-dim, ONNX — no PyTorch)** | Zero API cost, runs in the worker container, same library gives a cross-encoder reranker for M5. Alternative: hosted embeddings (OpenAI / Voyage) — better quality, costs money, needs a key. |
| D4 | DB access | **SQLAlchemy 2.0 + psycopg 3 + Alembic**; async sessions in the API, sync sessions in the Celery worker (same driver, same models) | Celery tasks are synchronous; one driver for both keeps it simple. |
| D5 | RLS mechanism | Two Postgres roles: `app_owner` (runs migrations) and `app_user` (API + worker, **no BYPASSRLS**). Each request/job runs inside a transaction that does `SET LOCAL app.current_org_id = …`; RLS policies compare against `current_setting('app.current_org_id')`. | `SET LOCAL` is scoped to the transaction, so it is safe with pooled connections — exactly the booklet's §5.1 concern. |
| D6 | Frontend data layer | React Router + **TanStack Query** + `openapi-typescript` generated client + Tailwind | Gives loading/error/empty states almost for free. |
| D7 | Tenant routing in URLs | Org-scoped paths `/api/v1/orgs/{org_id}/...`, but **the server re-checks membership for every request** and sets the RLS context from the verified membership, never from the URL alone | Matches booklet §4.1. |
| D8 | Pace | Standard (12 weeks, ~16 project hrs/week) or Fast track (8–9 weeks, ~24 hrs/week) — see §6 | Your call based on semester load. |

---

## 4. Build order — milestones

Hours are realistic estimates *with Claude assisting*, including the time you need to read, understand and test the code. P-labels match the booklet.

### Backend critical path (P0)

| M | Milestone | Key deliverables | Acceptance gate | Est. hrs |
|---|---|---|---|---|
| **M0** | Foundation | Repo layout (booklet §15), `docker-compose.yml` with **postgres+pgvector, redis, minio, api, worker, frontend**; FastAPI app with settings (pydantic-settings), structured JSON logging + request-ID middleware; `/health` and `/ready` (checks DB, Redis, MinIO); Alembic set up with first empty migration; Celery app with a `ping` task; pytest + HTTPX test harness with a throwaway test DB; Vite+React+TS+Tailwind shell; `.env.example`; GitHub Actions CI running lint + tests; architecture note in `docs/architecture/` | `docker compose up` from a clean clone starts all 6 services; `/ready` reports all deps; CI green | 12 |
| **M1** | Auth + multi-tenancy + RLS | `users`, `organizations`, `memberships` (roles: owner/admin/member), `audit_logs`; register/login/refresh/me; create/list orgs; add members; `get_current_membership` dependency + role guard; RLS policies + `app_user` role; tenant-context helper used by **both** API and worker; seed script creating Org A / Org B | Automated tests prove: non-member gets 403/404, Member can't do Admin actions, a raw SQL query as `app_user` with Org B context cannot read Org A rows | 20 |
| **M2** | Document management | `documents` table; upload endpoint with extension + MIME + magic-byte + size checks, safe filenames, SHA-256 checksum; private MinIO bucket; list/detail/delete; short-lived presigned download URL issued only after ownership check | Org B cannot list/fetch/delete/download Org A's document (API **and** DB tests) | 14 |
| **M3** | Async ingestion | `ingestion_jobs`, `document_chunks` (vector(384) + HNSW index; the `tsvector` column came with M5); Celery pipeline: extract (pypdf / txt, page numbers kept) → normalize → chunk (configurable size/overlap, chunker version recorded) → embed in batches → persist in one transaction → mark `ready`; exponential-backoff retries; idempotency (delete-and-replace chunks per `document_id` + job attempt, unique `(document_id, chunk_index)`); outbox-style "commit DB row, then enqueue" with a reconciliation sweep for stuck `pending` jobs; status + retry endpoints | Upload returns in < 1 s; worker processes doc; re-running/duplicate-delivering the job doesn't duplicate chunks; malformed PDF → `failed` with a safe error code | 18 |
| **M4** | Basic RAG + chat | `conversations`, `messages`, `usage_logs`; query embedding → tenant-scoped pgvector search → relevance threshold + context budget → prompt that treats docs as untrusted data → LLM adapter → answer with `[n]` citations validated against the retrieved chunk IDs → abstain when evidence is weak; persist trace + token usage + latency | Grounded answer with valid citations on sample docs; out-of-scope question → honest "not supported by your documents"; injected "ignore previous instructions" doc doesn't change behaviour | 20 |

**After M4 you have a complete, demoable P0 product (minus deploy).** This is the most important checkpoint.

### Differentiators (P1)

| M | Milestone | Key deliverables | Acceptance gate | Est. hrs |
|---|---|---|---|---|
| **M5** | Hybrid retrieval + evaluation | Postgres full-text search (`tsvector` column; no GIN index, because row-level security prevents its use: [ADR 0009](decisions/0009-hybrid-retrieval.md)), RRF fusion (k tuned), cross-encoder reranking (tried and rejected, see the ADR); versioned eval set (60 labelled questions about 14 made-up documents of a fictional company) in `scripts/eval/`; script outputs Recall@K, Precision@K, MRR, p50/p95 retrieval latency to `docs/benchmarks/` | One command compares vector-only, keyword-only and hybrid on the same dataset | 18 |
| **M5b** | Real Gemini integration | After M5 is merged, before or alongside M6, planned and approved separately. Activate the existing Gemini adapter (no second integration), as the only hosted provider at first. API key only in the backend environment; the fake provider stays the default for automated tests. Opt-in live check on made-up documents with a fixed number of calls; add a limit for the total time of a model call; record the failure-to-abstain rate on the M5 questions that have no answer | With real calls, recorded: answers, citations, abstention, provider errors, token usage and latency. Automated tests still make no external call. **Needs explicit approval before the first call.** *Done on 2026-12-20 with 45 requests: [results](benchmarks/gemini-first-use.md). Only 7 questions without an answer were asked, too few for a failure-to-abstain rate.* | not estimated |
| **M6** | Semantic cache + model routing | Redis cache keyed by `org_id` + corpus version + embedding/model/retrieval config version; similarity threshold + TTL; invalidation on doc add/delete/permission change; rule-based router (simple vs complex) with model + reason logged; provider timeout fallback | Tenant A's cached answer is never returned to Tenant B (test); cache-off vs cache-on numbers recorded. *Done on 2026-12-21: [isolation test](../backend/tests/test_answer_cache.py), [numbers](benchmarks/question-matching.md#how-much-time-a-reused-answer-saves). The rule-based router is built but [off, because it did not help](benchmarks/two-models.md); the second model is only the backup. Also added: commands, [passages cut at paragraphs](benchmarks/passages.md), and a [second check](benchmarks/second-check.md), which is off.* | 14 |
| **M7** | Observability dashboard | Analytics endpoints aggregating real `usage_logs` / `ingestion_jobs`: request count, p50/p95 latency, tokens, estimated cost (clearly labelled), cache hit rate, ingestion failures, error rate; dashboard page with charts | Dashboard reads only real telemetry and only for the caller's org. *Done on 2026-12-23: [tests](../backend/tests/test_analytics.py), [what the numbers mean](decisions/0013-dashboard-numbers.md).* | 12 |

> Note: the booklet orders workflows (week 8) before the dashboard (week 9). I recommend **dashboard before workflows**, because the dashboard is P1 and workflows are P2 — if time runs short, the thing we drop should be the last thing on the list.

### Optional (P2) + release

| M | Milestone | Key deliverables | Acceptance gate | Est. hrs |
|---|---|---|---|---|
| **M8** | Controlled workflows | `workflow_runs`; typed tool registry (`search_documents`, `summarize_document`, `compare_documents`, `create_report`) with Pydantic-validated args, per-tool permission checks, step/token/time limits, audit logs; no shell/SQL/Python execution | ≥ 2 workflows demoable; a workflow can't touch a doc the user can't access (test). *Built on 2026-12-23: three workflows, [tests](../backend/tests/test_workflows.py), [decisions](decisions/0014-controlled-workflows.md). [Tried with Gemini](benchmarks/workflows.md).* | 16 |
| **M9** | Security hardening + test sweep | Complete the booklet §9.1 negative-test list, rate limits (Redis), upload/request budgets, secret scan (e.g. gitleaks in CI), prompt-injection test fixtures, CORS lockdown | All §9.1 tests green; no known cross-tenant leak. *Built on 2026-12-23: [risks and tests](security.md), [decisions](decisions/0015-limits-and-safe-settings.md). Orders in documents were tried only once with a real model.* | 12 |
| **M10** | Deployment + benchmarks | AWS: API + worker on ECS Fargate (or a single EC2 with Compose — cheaper, simpler), RDS Postgres with pgvector, ElastiCache/Redis, private S3, secrets via SSM/Secrets Manager, HTTPS; frontend on Vercel or S3+CloudFront; smoke tests; controlled load test (k6/Locust); benchmark report using booklet §14.1 template | A third party can use the demo; benchmark method documented | 18 |
| **M11** | Docs + placement polish | README with diagrams, setup, screenshots, API docs, demo video, limitations, resume bullets (only measured numbers), interview notes | Booklet §19 checklist ticked | 10 |

**Total ≈ 184 hours.**

### Frontend track (trails the backend by one slice)

| F | Screen(s) | Built during |
|---|---|---|
| F0 | App shell, routing, Tailwind, API client generation script, auth-aware layout | M0 |
| F1 | Register / login, org switcher, create org, members page (role-aware buttons — cosmetic only; server enforces) | M1 |
| F2 | Documents page: drag-and-drop upload, list with live status (polling), detail, delete, failure + retry | M2–M3 |
| F3 | Chat: conversation list, message thread, clickable citations showing chunk/page | M4 |
| F4 | Analytics dashboard | M7 |
| F5 | Workflows: pick type, select docs, run, view result + audit trail | M8 |

---

## 5. Critical path and what we cut first

```
M0 → M1 (RLS) → M2 → M3 → M4 → M9 (security tests) → M10 (deploy)
```

- **Never cut:** tenant isolation, citations/abstention, tests, a working deployment.
- **Cut order if behind:** M8 workflows → model routing → semantic cache → dashboard polish.
- **De-risking extra (recommended):** do a quick, throwaway **deployment dry run right after M4** (single EC2 + Compose, torn down the same day). Cloud surprises (pgvector version on RDS, CORS, HTTPS, memory limits) then show up in week 5, not week 11.

---

## 6. How fast can we go?

| Track | Project hrs/week | P0 product (end of M4) | P1 done (M7) | Deployed + documented |
|---|---|---|---|---|
| Standard (booklet) | ~16 | end of Week 5 | Week 8 | Week 12 |
| **Fast track** | ~24 | end of Week 4 | Week 6 | Week 8–9 |

What makes us fast without cutting quality:
1. **Docker Compose from day 1** — no "works on my machine" debugging later.
2. **Generated TS client** — frontend never hand-writes API types.
3. **`FakeLLM` + fixture docs** — tests are fast, free and deterministic; real-provider calls only in a few smoke/eval runs.
4. **Seed script with two orgs** — every manual check is also a tenant-isolation check.
5. **CI from Week 1** — every commit runs tests, so regressions are caught immediately.
6. **Small slices (2–6 hours each)** — each ends with a commit you understand and could explain.

What *not* to do to go faster: skip tests, skip reading the code, or generate a whole milestone in one shot. The booklet is explicit that you must be able to defend every module.

---

## 7. Week 1 / M0 — ordered task list

Each task is one reviewable slice and one commit.

| # | Task | Files | Done when |
|---|---|---|---|
| 0.1 | Repo skeleton + docs | folders per booklet §15, `docs/architecture/overview.md`, `docs/decisions/0001-modular-monolith.md`, `.env.example`, `.editorconfig`, update `.gitignore` | Structure matches booklet; no secrets |
| 0.2 | Backend project | `backend/pyproject.toml` (uv, Python 3.12, FastAPI, pydantic-settings, SQLAlchemy, psycopg, alembic, structlog, ruff, pytest, httpx), `app/main.py`, `app/core/config.py`, `app/core/logging.py`, request-ID middleware | `uv run uvicorn app.main:app` serves `/health` |
| 0.3 | Compose infra | `docker-compose.yml`: `pgvector/pgvector:pg17`, `redis:7`, `minio`, bucket-init job; `backend/Dockerfile` | `docker compose up` brings infra up healthy |
| 0.4 | DB + migrations | `app/db/session.py`, Alembic config, migration `0001` enabling `vector` extension and creating `app_owner` / `app_user` roles | `alembic upgrade head` works in the container |
| 0.5 | Readiness | `/ready` checks Postgres, Redis, MinIO with timeouts | `/ready` returns per-dependency status; returns 503 if one is down |
| 0.6 | Worker | `worker/worker_app.py`, `ping` task, worker service in Compose sharing backend image/config | `ping` task round-trips through Redis |
| 0.7 | Test harness | `backend/tests/conftest.py` (test DB, HTTPX AsyncClient), tests for health/ready | `pytest` green locally and in Compose |
| 0.8 | Frontend shell | `frontend/` Vite + React + TS + Tailwind + React Router + TanStack Query; page that calls `/health` | `npm run dev` shows API status |
| 0.9 | CI | `.github/workflows/ci.yml`: ruff, pytest (with Postgres+pgvector service), frontend typecheck + build | CI green on push |
| 0.10 | README setup section | How to clone, configure `.env`, `docker compose up`, run tests | A fresh clone works by following only the README |

Week 1 tag: `v0.1-foundation`.

---

## 8. How we work each session

For every slice Claude follows the booklet §16.2 format: **TASK → PLAN → IMPLEMENTATION → VERIFICATION → HANDOFF**, with:
- the plan shown and approved before substantial changes,
- only real, actually-run test results reported,
- a short "what you must understand" explanation per slice,
- a suggested commit message and the next smallest task.
