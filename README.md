# distributed-rag-workflow-engine

Multi-tenant RAG and agentic workflow engine: organizations upload private documents, which are
processed asynchronously, and ask grounded questions with source citations.

> Status: **Week 1 — Foundation complete.** See [the implementation plan](docs/IMPLEMENTATION_PLAN.md)
> and [the architecture overview](docs/architecture/overview.md).

## Stack

FastAPI · PostgreSQL 17 + pgvector · Redis · Celery · S3-compatible object storage (MinIO locally, Chainguard image) ·
React 19 + TypeScript + Vite + Tailwind · Docker Compose · GitHub Actions CI

## Run locally

Prerequisites: Docker Desktop, and (optional, for running tests outside Docker) [uv](https://docs.astral.sh/uv/).

```powershell
# 1. Configure: copy the template, then replace every change-me value
Copy-Item .env.example .env

# 2. Start everything: postgres, redis, minio, migrate (one-shot), api, worker, frontend
docker compose up --build -d

# 3. Check it
curl http://127.0.0.1:8000/health     # {"status":"ok"}         - process is alive
curl http://127.0.0.1:8000/ready      # {"status":"ready",...}  - Postgres, Redis, storage reachable
```

- Web app: <http://127.0.0.1:5173> (shows live system status)
- API docs (Swagger UI): <http://127.0.0.1:8000/docs>
- MinIO console: <http://127.0.0.1:9001> (log in with `S3_ACCESS_KEY` / `S3_SECRET_KEY` from `.env`)

Frontend details: [frontend/README.md](frontend/README.md).

## Tests

```powershell
# Inside Docker (uses the separate ragengine_test database)
docker compose run --rm tests

# Or on the host, from backend/ (needs the compose services running)
cd backend
uv run pytest                      # everything
uv run pytest -m "not integration" # only tests that need no services
uv run ruff check . ; uv run ruff format --check .
```

Check the worker end to end (host → Redis → worker container → result):

```powershell
cd backend
uv run python -c "from worker.tasks.system import ping; print(ping.delay().get(timeout=30))"   # pong
```

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push and pull request:

- **Backend:** builds the image, runs ruff, then runs pytest through the same Docker Compose stack
  used locally (with freshly generated throwaway credentials).
- **Frontend:** oxlint, TypeScript typecheck, production build, and a check that the generated API
  types match the backend's OpenAPI schema.

## Repository layout

```
backend/
  app/            FastAPI app: api/, core/ (config, logging, middleware), db/, models/,
                  schemas/, services/
  worker/         Celery app and tasks (shares code with app/, see ADR 0001)
  migrations/     Alembic migrations (run as the owner role)
  tests/
  scripts/        export_openapi.py (feeds the frontend's generated API types)
frontend/         React app: api/, components/, features/, pages/
infrastructure/   Postgres first-start script (roles + databases)
docs/             architecture/, decisions/ (ADRs), benchmarks/, implementation plan
```

## Security notes

- The API and worker connect as `app_user`, which is not a superuser, cannot bypass row-level
  security and cannot alter the schema. Only migrations use the owner role ([ADR 0003](docs/decisions/0003-database-roles.md)).
- All published ports bind to `127.0.0.1` only.
- `.env` is git-ignored; never commit real credentials.
