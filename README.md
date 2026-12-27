# Evidoc

A distributed multi-tenant RAG and agentic workflow engine. Organizations upload private documents, which
are processed asynchronously, and ask questions. Every answer shows the passages it comes from: the name
stands for evidence and documents.

> Status: **in development, Week 10 of 12.** Questions and answers with citations work (Week 5) and
> were [tried with a real model](docs/benchmarks/gemini-first-use.md). Vector, keyword and hybrid search are
> built and [compared](docs/benchmarks/week6-retrieval.md) (Week 6); vector search is the default. A reranker was tried and rejected. Verified answers are
> [reused](docs/decisions/0010-answer-cache.md) within one organization, and there are commands such as `/compare` (Week 7). Owners and admins see
> [how the app is used](docs/decisions/0013-dashboard-numbers.md) on a dashboard (Week 8). [Workflows](docs/decisions/0014-controlled-workflows.md) summarize or compare whole documents and write reports with sources (Week 9);
they were [tried with Gemini](docs/benchmarks/workflows.md). Requests are limited, organizations have budgets, and there is a list of [risks and their tests](docs/security.md)
(Week 10). People join with an [invitation link and an organization ID](docs/login-system.md), or ask and are approved. [Emails](docs/decisions/0017-emails.md) bring invitations and
links for a forgotten password; on a developer's computer, they all go to a test mailbox. The [online version](docs/guides/going-online.md) is prepared and was tried on a developer's computer. Not deployed yet. See
> [the implementation plan](docs/IMPLEMENTATION_PLAN.md) and [the architecture overview](docs/architecture/overview.md).

## Stack

FastAPI · PostgreSQL 17 + pgvector · Redis · Celery · S3-compatible object storage (MinIO locally, Chainguard image) ·
pypdf · fastembed (local embeddings) ·
React 19 + TypeScript + Vite + Tailwind · Docker Compose · GitHub Actions CI

## Run locally

Prerequisites: Docker Desktop, and (optional, for running tests outside Docker) [uv](https://docs.astral.sh/uv/).

```powershell
# 1. Configure: copy the template, then replace every change-me value
Copy-Item .env.example .env

# 2. Start everything: postgres, redis, minio, mailpit, migrate (one-shot), api, three workers, frontend
docker compose up --build -d

# 3. Check it
curl http://127.0.0.1:8000/health     # {"status":"ok"}         - process is alive
curl http://127.0.0.1:8000/ready      # {"status":"ready",...}  - Postgres, Redis, storage reachable
```

- Web app: <http://127.0.0.1:5173> (sign in, join, documents, chat, workflows, members, analytics, system status)
- Test mailbox with all emails of the app: <http://127.0.0.1:8025> (it passes nothing on)
- API docs (Swagger UI): <http://127.0.0.1:8000/docs>
- MinIO console: <http://127.0.0.1:9001> (log in with `S3_ACCESS_KEY` / `S3_SECRET_KEY` from `.env`)

### Demo data

```powershell
cd backend
uv run python scripts/seed_demo.py
```

Creates two organizations (Acme Corp and Globex) with three users: `alice@example.com`,
`bob@example.com` and `carol@example.com`, who belongs to both. The shared password is
`DEMO_PASSWORD` in [the script](backend/scripts/seed_demo.py).

### Emails

By default, every email goes to the test mailbox, and nobody else gets it. For a real mail service, set `SMTP_HOST` and the settings
below it in [.env.example](.env.example), then run `docker compose up -d --no-deps api email-worker`. With `EMAIL_DELIVERY=off`, owners copy invitation links,
and there is no "forgot password". Reasons and limits: [ADR 0017](docs/decisions/0017-emails.md).

### Language model

By default, answers come from a built-in fake that only quotes your documents. It needs no account
and sends nothing anywhere. To use Google Gemini, read [the guide](docs/guides/gemini.md) first: free-tier
prompts may be used by Google and read by people. There is also an adapter for [Groq](docs/guides/groq.md), alone or
[together with Gemini](docs/decisions/0011-two-models.md), which was not better for harder questions in [our test](docs/benchmarks/two-models.md).

Frontend details: [frontend/README.md](frontend/README.md).

## Tests

```powershell
# Inside Docker (uses the separate ragengine_test database and documents-test bucket)
docker compose run --rm tests

# Or on the host, from backend/ (needs the compose services running)
cd backend
uv run pytest                      # everything
uv run pytest -m "not integration" # only tests that need no services
uv run ruff check . ; uv run ruff format --check .
```

After changing worker code, restart the workers: `docker compose restart worker workflow-worker email-worker` (only the API reloads itself). After pulling a new
migration, run `docker compose up --build -d`, because migrations run from the image. After a change of how
documents are cut, existing ones keep their old passages until somebody chooses "Process again" on the Documents page.

Check the worker end to end (host → Redis → worker container → result):

```powershell
cd backend
uv run python -c "from worker.tasks.system import ping; print(ping.delay().get(timeout=30))"   # pong
```

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push and pull request:

- **Backend:** builds the image, runs ruff, then runs pytest through the same Docker Compose stack
  used locally (with freshly generated throwaway credentials).
- **Frontend:** oxlint, TypeScript typecheck, production build, tests in a real browser (Playwright), and a check that
  the generated API types match the backend's OpenAPI schema.

[`.github/workflows/security.yml`](.github/workflows/security.yml) also runs every Monday. It looks for secrets in the whole history
(gitleaks) and for packages with known security holes (`uv audit`, `npm audit`).

## Repository layout

```
backend/
  app/            FastAPI app: api/, llm/ (language model providers), core/ (config, logging, errors), db/ (sessions, tenant
                  context), models/, schemas/, security/ (passwords, tokens, access rules), services/, workflows/
  worker/         Celery app and tasks (shares code with app/, see ADR 0001)
  migrations/     Alembic migrations (run as the owner role)
  tests/
  scripts/        export_openapi.py (feeds the frontend's generated API types), seed_demo.py, eval/ (measurements)
frontend/         React app: src/ (api/, components/, features/, pages/), e2e/ (browser tests)
infrastructure/   Postgres first-start script (roles + databases)
docs/             architecture/, decisions/ (ADRs), benchmarks/, implementation plan
```

## Security notes

- Tenant isolation has two independent layers: membership and role checks in the API, and
  row-level security in PostgreSQL ([ADR 0005](docs/decisions/0005-tenant-context-and-rls.md)).
  `backend/tests/test_tenant_isolation.py` and `test_documents.py` attack both.
- Uploaded files are checked by content, stored in a private bucket, and downloaded through signed
  links that expire after a minute ([ADR 0006](docs/decisions/0006-document-storage.md)).
- A document's text is sent to an external AI provider only after an owner or admin allows it for that
  document; off by default, and every change is logged ([ADR 0008](docs/decisions/0008-rag-and-llm-provider.md)).
- Reused answers are kept apart per organization, and their passages are looked up again under row-level security
  ([ADR 0010](docs/decisions/0010-answer-cache.md)).
- The dashboard is only for owners and admins, and shows no question, answer or name ([ADR 0013](docs/decisions/0013-dashboard-numbers.md)).
- Workflows follow fixed steps. The model cannot run code, query the database or choose a tool, and each step checks permission, consent and
  limits again ([ADR 0014](docs/decisions/0014-controlled-workflows.md)). Results are private to the person who started them.
- Citations show which passage an answer points to. They do **not** prove that the passage supports the
  answer: open the source to check.
- Wrong passwords, questions, uploads and workflows are limited, and each organization has a daily budget for real AI
  ([ADR 0015](docs/decisions/0015-limits-and-safe-settings.md)).
- Members use documents, and editors, admins and owners add them, because all answers are based on them ([ADR 0018](docs/decisions/0018-editor-role.md)).
- Links in emails work once and for a short time, and only their hashes are stored. Until people have confirmed their address, they cannot
  join or create an organization ([ADR 0017](docs/decisions/0017-emails.md)).
- [All risks with their controls and tests](docs/security.md), and what is **not** protected: for example, uploaded files are not
  scanned for viruses.
- The API and worker connect as `app_user`, which is not a superuser, cannot bypass row-level
  security and cannot alter the schema. Only migrations use the owner role ([ADR 0003](docs/decisions/0003-database-roles.md)).
- All published ports bind to `127.0.0.1` only.
- `.env` is git-ignored; never commit real credentials.
