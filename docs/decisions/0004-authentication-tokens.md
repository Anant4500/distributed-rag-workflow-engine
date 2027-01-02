# ADR 0004 — Short access tokens plus rotating refresh tokens

- Status: accepted
- Date: 2026-12-19

## Decision

| | Access token | Refresh token |
|---|---|---|
| What | Signed JWT (HS256) | 256 random bits |
| Lifetime | 15 minutes | 14 days, replaced on every use |
| Browser storage | JavaScript memory only | httpOnly, SameSite=Strict cookie, sent to `/api/v1/auth` only |
| Server storage | None | SHA-256 hash in `refresh_tokens` |

- Passwords are hashed with Argon2id. An unknown email and a wrong password give the same answer
  and take the same time.
- The access token contains only the user ID. **Organization and role are looked up on every
  request**, so removing or demoting someone takes effect immediately.
- **Reuse detection:** a refresh token works once. If a used one appears again, someone holds a
  copy, so the whole login session is revoked. Reuse within 10 seconds is allowed, because two
  browser tabs can legitimately refresh at the same moment.

- **One after the other:** signing in, renewing, signing out and choosing a password first lock the
  person. Since January 2027: before, a session that was renewed at the same moment as a password
  change could survive it.

## Alternatives

- *Tokens in localStorage:* simpler, but any injected script could steal a long-lived login.
- *Server-side sessions only:* also sound, and easier to revoke. JWTs avoid a session lookup, though
  we still read the user and membership on each request.
- *Managed auth (Clerk, Supabase):* faster to build, less to learn and explain.

## Known limits

- After signing out, an already issued access token stays valid for up to 15 minutes.
- Registration reveals whether an email has an account. "Forgot password" does not.
- Since 2026-12-24, people confirm their address and can choose a new password with a link by email: [ADR 0017](0017-emails.md).
- After a password change, other devices are signed out, but an access token that was issued before works for up to 15 minutes.
- Wrong passwords and new accounts are limited since 2026-12-23: [ADR 0015](0015-limits-and-safe-settings.md).
- SameSite=Strict needs the frontend and API on the same site (for example `app.x.com`, `api.x.com`).
