# ADR 0003 — Separate database roles for migrations and runtime

- Status: accepted
- Date: 2026-12-19

## Context

Row-level security (RLS) only protects data if the role running queries is subject to it.
PostgreSQL superusers, roles with `BYPASSRLS`, and (by default) table owners all skip RLS
policies. The booklet (§5.1) requires least-privilege roles where "ordinary application roles must
not bypass RLS".

## Decision

| Role | Who uses it | Privileges |
|---|---|---|
| `postgres` (superuser) | Only the container's first-start script | Creates the two roles, the databases and the `vector` extension |
| `app_owner` | `migrate` and `tests` containers (Alembic) | Owns the database and its tables; runs DDL |
| `app_user` | API and worker at runtime | `NOSUPERUSER NOBYPASSRLS`; can only `SELECT/INSERT/UPDATE/DELETE` on tables, cannot create or alter them |

- Migration `0001` sets **default privileges**, so every table `app_owner` creates later is
  automatically usable (but not alterable) by `app_user`.
- The API and worker containers are **not given** the owner password at all.
- From Week 2, every tenant-owned table gets `ENABLE ROW LEVEL SECURITY` and policies based on
  a per-transaction setting (`SET LOCAL app.current_org_id`).

## Consequences

- A bug in application code cannot drop or alter tables, and cannot skip RLS.
- An automated test checks that `app_user` is not a superuser, has no `BYPASSRLS` and cannot create
  tables.
- In AWS (Week 11) the same two roles are created once by a bootstrap step instead of the container
  init script.
