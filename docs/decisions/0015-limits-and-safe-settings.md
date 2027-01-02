# ADR 0015 — Limits, budgets and safe settings

- Status: implemented and tested. The settings for production were not used online yet
- Date: 2026-12-23

## Problem

Tenants are kept apart since Week 2, but nothing was limited: anybody could try passwords as often as they liked, and one person could use up the free AI quota of
everyone. And nothing stopped us from going online with settings that are only meant for a developer's computer.

## Decision

### 1. Request limits

| What | Limit | Per |
|---|---|---|
| Wrong passwords | 5 in 15 minutes | account and internet address |
| Wrong passwords | 30 in 15 minutes | internet address |
| New accounts | 5 per hour | internet address |
| New organizations | 5 per day | person |
| Opening or using invitation links | 100 per hour | internet address |
| Asking to join, also with a wrong ID | 10 per hour, 30 per hour | person, internet address |
| Inviting (each time for up to 500 people) | 30 per hour | person |
| Emails with a link for an account ([ADR 0017](0017-emails.md)) | 3 per hour, 10 per hour and 20 per day | email address, internet address |
| Opening or using such a link | 30 per hour | internet address |
| Questions | 10 per minute, 100 per day | person, in all organizations together |
| Uploads and processing again | 30 per hour | person |
| Workflows | 10 per hour | person |

The numbers are small, because this is a portfolio project on free plans. Each is a setting (`.env.example`). Above a limit, the API answers 429 with a `Retry-After` header, and
the page says when to try again.

**How it counts** (`backend/app/services/rate_limits.py`). Redis keeps the time of each request in a sorted set. A small script removes those that are too old, counts the rest, and adds the
new one if there is room. Redis runs a script without anything in between, so two requests at the same moment cannot both get the last place.

**Wrong passwords.** An attempt is counted *before* the password is checked, and taken back if it was right. Counting afterwards would let a hundred guesses at the same moment through. Once the
limit is reached, the right password is refused as well: otherwise the answer would tell that it was right. The limit is for account and address *together*, because with one for the account alone,
anybody could lock out its owner.

**The internet address** comes from the connection. Our code does not read `X-Forwarded-For`, because anybody can write anything into it. Behind a proxy, uvicorn may use it, but only from the
addresses in `FORWARDED_ALLOW_IPS`. IPv6 addresses count by their first 64 bits, because every home has 2^64 of them.

**If Redis is down, nothing is limited,** and the log says so. The other choice is that nobody can sign in. Redis cannot be reached from outside. The budgets of the organizations below do
not need it.

### 2. Budgets

| What | Budget |
|---|---|
| Requests to real AI models | 300 per day and organization, chat and workflows together |
| Requests of the whole app to Gemini, and to Groq | 400 and 90 in 24 hours, because all organizations share one key |
| Documents | 500 per organization, 1 GB together. 3 GB for all organizations |
| Emails ([ADR 0017](0017-emails.md)) | 50 in 24 hours per organization, 90 for the whole app, of which 20 are kept for accounts |

The budgets of an organization are counted in PostgreSQL, from rows that exist anyway (`usage_logs`, `workflow_steps`, `documents`). So they work without Redis, and the numbers are those of the dashboard. A question is
not the same as a request: a reused answer, the test mode, or a question without fitting passages needs none, a workflow up to 8.

**Why 3 GB for all.** Anybody can create organizations, so their own limit does not protect the disk. Files are only a part of it: 1 MB of plain text needed 6.6 MB in the database and 2.4 MB in each
backup (measured with 10,000 made-up passages), and [seven backups](../guides/going-online.md#backups) stay on the server. In the worst case, 3 GB of files need about 94 GB. PDF files contain far less text, so they need much less.
Row-level security hides the documents of other organizations, so the database function `app_stored_bytes` adds them up. It returns one number and nothing else. It was added in January 2027 (migration `0014_total_storage`).

If the number of the whole app is reached, this counts like a refusal by the provider: a backup model may still answer.

The budget is checked *before* the last check of "Allow external AI", so that consent keeps the last word before a request leaves.

### 3. Safe settings

- With `ENVIRONMENT=production`, the API refuses to start if limits are off, if emails are sent without encryption, if `CORS_ORIGINS` or the address for downloads is not a public `https://` address, or if a password is still the
  example. It names all problems at once, and never a value.
- Every answer has headers that forbid browsers to guess types, to show it inside a foreign page, or to keep a copy.
- The finished website allows scripts, styles, pictures and requests only from its own address (Content Security Policy). Whatever serves it online must send the headers from
  `frontend/vite.config.ts`.
- In production there is no interactive API documentation, and browsers are told to use only HTTPS.

### 4. Invisible text

Some characters are invisible, but some AI models read them. A document could hide orders in them that nobody sees in the source. They are removed from everything that is sent to a model. What is
stored and shown does not change, so no document has to be processed again.

### 5. Automatic checks

On GitHub, gitleaks looks for secrets in the whole history, and `uv audit` and `npm audit` for packages with known security holes, also every Monday.

## Consequences

- Several requests at the same moment can go over a *budget* by a few, because nobody waits for anybody while it is counted. The *request limits* are exact.
- People behind one address, such as a school, share the limits for wrong passwords and new accounts.
- Somebody with many addresses gets 5 guesses with each. Passwords have at least 12 characters, so that is still hopeless for a good one, but not for one that was stolen elsewhere.
- Behind a proxy without `FORWARDED_ALLOW_IPS`, all visitors have the address of the proxy and share the limits. This must be set when the app goes online.
- There is no protection against a flood of requests from many computers. That is the task of the network in front of the app.

## Alternatives

- **Counting per calendar minute:** one number instead of a list, but allows twice as much around the full minute. With limits of at most a few hundred, the list is small.
- **A package for limits:** a new dependency instead of a script of about 20 lines, and taking back a right password would still be our own code.
- **Counting in PostgreSQL:** exact and without Redis, but each request would write a row, and rows of different tenants would need their own rules.
- **Blocking an account after wrong passwords:** common, but then anybody can lock out anybody.
- **Refusing everything while Redis is down:** safer against guessing, but a small problem would close the whole app.
