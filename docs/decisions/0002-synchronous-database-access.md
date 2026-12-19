# ADR 0002 — Synchronous SQLAlchemy sessions in both API and worker

- Status: accepted (revises plan decision D4)
- Date: 2026-12-19

## Context

The implementation plan (D4) proposed async SQLAlchemy sessions in the API and sync sessions in
the Celery worker. While starting Week 1 two problems became clear:

1. **Windows development.** psycopg 3's async mode cannot run on Windows' default
   `ProactorEventLoop`, so running the API or tests directly on a Windows host would fail.
2. **Shared code.** Celery tasks are synchronous. With an async API, every repository and service
   used by both the API and the worker (tenant context, document repository, retrieval) would need
   an async *and* a sync version.

## Decision

Use **synchronous** SQLAlchemy 2.0 sessions with the psycopg 3 driver everywhere. FastAPI
endpoints that touch the database are plain `def` functions; FastAPI runs them in a thread pool,
so they do not block the event loop.

## Consequences

- One set of repositories/services, used unchanged by API and worker.
- Works the same on Windows, macOS, Linux and in Docker.
- Concurrency is bounded by the thread pool (default 40 threads per API process). That is far more
  than this project needs; if a measured need appears, specific hot endpoints (for example LLM
  streaming) can be made async without changing the data layer.
