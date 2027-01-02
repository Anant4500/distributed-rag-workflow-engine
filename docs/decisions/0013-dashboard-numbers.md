# ADR 0013 — The numbers of the dashboard

- Status: implemented
- Date: 2026-12-23

## Problem

Owners and admins should see how their organization uses the app: how many questions get an answer, how fast, how often an answer is
reused, what the AI costs, and how many documents could not be processed and why. Such numbers mislead easily, for example if the test mode is
mixed with real models, or if something unknown is shown as zero.

## Decision

`GET /api/v1/organizations/{id}/analytics` calculates everything from the tables that the app fills anyway: `usage_logs` for questions,
`workflow_steps` for the AI requests of workflows ([ADR 0014](0014-controlled-workflows.md)) and `ingestion_jobs` for documents. Nothing is counted twice or in advance, and there is no new table. The period is 7, 30 or
90 days.

**What the numbers mean**

| Number | Meaning |
|---|---|
| Answered / Nothing found / Failed | Each question once. "Nothing found": no suitable passage, or the model found no answer in them. "Failed": the user saw an error |
| Typical time | The median: half of the answers were faster |
| Slowest cases | 95% were at least this fast. Always the time of a real answer, not an estimate between two |
| Reused | Share of the questions that were looked up in the store of saved answers |
| Requests | Each request to a model, so a question with a backup or a second check counts more than once here. Requests of workflows are included |
| Estimated cost | Reported tokens × the prices in `.env` at the time of the question. Not a bill |

**Rules**

- **Real AI and test mode are never added up.** The test mode needs milliseconds, a real model seconds.
- **Unknown is not zero.** Tokens that a provider did not report and costs without a price are shown as "Not known".
- **A question that needed the backup model counts once,** although it has two rows. The time of the first try is added, because the
  user waited for it. Two rows belong together only if they have the same request ID, the second names the model of the first, and
  they are at most 5 minutes apart, because a client can choose its own request IDs and use one again.
- **A day begins at midnight on the reader's clock.** The browser sends its difference to UTC in minutes. It does not send the name of
  the time zone, because Chrome can report an old name such as "Asia/Calcutta", which our server and database do not know.

**Who can see it**

Only owners and admins. The server checks the role (members get 403, outsiders 404), and row-level security limits every query to the
organization, as everywhere ([ADR 0005](0005-tenant-context-and-rls.md)). The page shows no question, answer or name. Hiding the
tab from members is only for convenience.

**The page**

The chart is made of plain HTML elements, without a chart library. All its numbers are also in a table. The three colors were checked
with a program for the common kinds of color blindness.

## Consequences

- The numbers are always up to date, but calculated again for each visit. With 45,000 invented questions in 90 days, that
  view took about 0.5 seconds (a single run on a laptop). A first version compared each row with all others and had not finished
  after two minutes. Now the rows are read once, with window functions. Since January 2027, all numbers about questions come from one query, so that the rows are also sorted only once: 0.4 instead of 1.2 seconds for 60,000 questions ([measured](../benchmarks/speed.md)). With far more questions, daily sums would have to be stored.
- Deleting a document also deletes its jobs, so its processing disappears from the numbers. Questions stay.
- The time is measured inside the app, without network and login. The processing time of documents includes waiting for a worker.
- One difference to UTC is used for the whole period: days before a change to or from summer time are one hour off.
- In a small organization, an admin can sometimes guess who asked a question, although no name is shown.
- The backend is covered by tests with values that were worked out by hand. The page was compared by hand with queries that
  were written separately. Since 2026-12-24, browser tests check it as well (`frontend/e2e/analytics.spec.ts`).

## Alternatives

- **Prometheus and Grafana:** made for the people who run the servers. It does not know organizations or roles, so it cannot show each
  customer only their own numbers. It may still be useful for operating the app.
- **A table with daily sums:** faster with very much data, but it can disagree with the real rows, and the days of a reader in another
  time zone could not be calculated from it.
- **A chart library:** a new package for one simple chart.
