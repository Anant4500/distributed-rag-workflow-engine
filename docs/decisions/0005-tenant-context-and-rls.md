# ADR 0005 — Tenant context and row-level security

- Status: accepted
- Date: 2026-12-19

## Context

All organizations share the same tables. One forgotten `WHERE organization_id = ...` must not expose
another tenant's data.

## Decision

Two independent layers:

1. **Application:** `get_org_context` finds the caller's active membership before anything else
   runs, and `require_role` checks their role. Services only accept the resulting `OrgContext`.
2. **PostgreSQL:** RLS policies compare each row with two settings, `app.current_user_id` and
   `app.current_org_id`.

```
Bearer token -> user -> set user ID -> find membership (RLS shows only your own rows)
             -> found?  no: 404
                        yes: set organization ID -> check role -> run the query under RLS
```

- Settings are transaction-local, so a pooled connection cannot carry them to another request.
  `TenantSession` sets them again whenever a new transaction starts.
- If nothing is set, the policies match no rows: the system **fails closed**.
- Outsiders get 404, not 403, so they cannot find out which organizations exist.
- `audit_logs` is append-only for the runtime role.
- Background jobs use `tenant_session(organization_id)`.

## What RLS does not do

- It protects against missing filters, not against an attacker who can run their own SQL as
  `app_user`: they could change the setting. Parameterized queries remain essential.
- `users` and `refresh_tokens` are global, not tenant-owned, so they have no RLS. Login must find a
  user before any tenant is known. The application limits what it returns from them.
- Table owners skip RLS. Only migrations use the owner role. `FORCE ROW LEVEL SECURITY` is not
  used, because a future data migration would then silently change zero rows.

## Rule for new tables

Any table with an `organization_id` column needs RLS and policies in the same migration.
`test_every_tenant_table_has_rls` fails otherwise.
