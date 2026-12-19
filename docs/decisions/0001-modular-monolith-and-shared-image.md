# ADR 0001 — Modular monolith with a separately running worker

- Status: accepted
- Date: 2026-12-19

## Context

The booklet asks for a modular monolith (one API codebase) plus a separate background worker,
and explicitly rejects microservices unless a measured need appears. The worker must use "the
same validated configuration and database access patterns" as the API (booklet §4.1).

## Decision

- One Python project in `backend/` contains both the API (`backend/app/`) and the Celery worker
  (`backend/worker/`).
- One Docker image is built from `backend/`. Compose runs it three ways: `migrate` (one-shot),
  `api` (uvicorn) and `worker` (celery).
- **Deviation from the booklet's folder sketch:** the booklet draws `worker/` at the repository
  root. We place it at `backend/worker/` so the worker can import the same settings, models,
  repositories and services as the API without path hacks or a second package.

## Consequences

- No duplicated models or config; a change to a model is automatically seen by the worker.
- API and worker scale independently (different containers) even though they share code.
- If a part ever needs to become its own service, the module boundaries (`services/`,
  `repositories/`) make the split possible later.
