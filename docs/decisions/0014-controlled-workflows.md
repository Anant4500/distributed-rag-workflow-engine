# ADR 0014 — Controlled workflows

- Status: implemented. Tested with invented models, in test mode and in [three small rounds with Gemini](../benchmarks/workflows.md)
- Date: 2026-12-23

## Problem

The chat sees at most 6 passages. That is enough for a question, but not for "summarize this contract" or "compare these two policies".
Such tasks need several steps and a longer time, and each step can go wrong, cost AI requests or touch a document that the person may not use.

The booklet asks for a small set of typed tools with checked arguments, permissions, limits and a log, and forbids shell access, running
code and free access to the database.

## Decision

**Three workflows. Our code decides the steps, the model only writes text.**

| Workflow | Input | Steps |
|---|---|---|
| Summarize | 1 document | read everything → write |
| Compare | 2 or 3 documents, optional topic | read each one → write |
| Report | a topic | the model suggests searches → search up to 5 times → write |

The model cannot call a tool. It has no list of tools, and its text is never run as code or used as a command. Only in a report does its reply
change what happens next: it suggests up to 4 searches. It makes them **before it has seen any document**, so no text in a document can
influence them, and a suggestion can only become the words of a normal search.

**The four tools** (`backend/app/workflows/tools.py`)

| Tool | What is checked |
|---|---|
| `summarize_document` | access to the document, its size |
| `compare_documents` | access to *every* document before the first one is read, their size together |
| `search_documents` | the search of the chat: only this organization and, for real AI, only documents with consent |
| `create_report` | the topic, the form of the result, its sources |

`call_tool` is the only way to use one: the name must be known, the arguments must fit a strict schema, unknown fields are refused.
No tool writes to a document, sends a message or has any other effect outside. A future one that does would need a person to confirm it.

**What every step has to pass** (`execution.py`)

- Is the run still wanted (not deleted or given up)? Is the person still a member?
- Directly before each AI request: do the documents still exist, and is "Allow external AI" still on? This is checked twice in different ways, so
  that one mistake cannot switch off both.
- The limits, which are fixed in the code: 20 steps, 8 AI requests, 5 searches, 200,000 tokens, 10 minutes, 300,000 characters (about 100 pages)
  or 900 passages for documents that are read completely. A longer document is refused before the start, because a summary of only its first
  part would look complete.

**Long documents.** Up to 60,000 characters go into one request. More is read in parts: the model takes notes on each part and then writes the result from
the notes. The notes keep the numbers of the passages, and the result may cite only passages that the notes name. If nothing was noted about a part, the
result says so.

**Sources.** The rules of the chat apply ([ADR 0008](0008-rag-and-llm-provider.md)): one wrong or broken citation rejects the whole text. A section without
any source is left out, and the reader is told. The only exception is "What was not found", because nothing can prove that something is missing.

**Consent.** "Allow external AI" used to mean that passages can be sent with a question. A workflow can send the whole text, so the question that owners and
admins have to confirm now says so. Documents that were allowed before keep their setting.

**Two tables**

| Table | Contents | Who can read it (row-level security) |
|---|---|---|
| `workflow_runs` | topic, chosen documents, searches, result | only the person who started it, like a chat. Not even the owner of the organization |
| `workflow_steps` | tool, person, status, time, tokens, cost, numbers and IDs. **Never any text** | the organization, so that the dashboard can add up AI requests |

The booklet names the columns `input_summary` and `output_summary`. Ours are `input` and `output`, because they hold checked data and not a summary. The result stores the
IDs of the cited passages and not their text, so a deleted document disappears from old results as well. If a run is deleted, its steps stay without it:
the requests were made.

**A worker of its own.** The new container `workflow-worker` runs the workflows. The existing worker opens files that people upload, which is the most dangerous work
in the app, and it never had the key of an AI provider. It still does not. And a long workflow does not keep uploads waiting.

**The provider that the page named.** A run remembers which provider the person was told about. If the worker is set up with another one, because only one container was
restarted, it stops before any request. Otherwise the page could say "nothing leaves this server" while the worker sends text to Google.

**Nothing is repeated.** A run is worked on once. If it fails, the person sees why and can start it again. The free tiers allow few requests, and a
repeated run could use them up unnoticed. For the same reason, each person can have only one unfinished run per organization. The backup model of the chat is not used either: a whole
document is too large for its free tier. A sweep every 30 seconds sends lost messages again and ends the runs of dead workers.

## Consequences

- One workflow can use several requests of the daily limit: one for a summary, two for a report, up to 8 for long documents.
- **A valid source does not prove that the model understood it.** That is as true here as in the chat, and a summary can also leave out something important.
- A report is written from at most 20 passages and says so. Something that it calls missing can still be in the documents. This happened in the test with
  Gemini: the suggested searches did not find a rule that a simpler question finds. The instruction was corrected, but no search finds everything.
- A comparison can put a right statement under the wrong heading, such as "What is the same". The app cannot check that.
- A comparison asks for a source from each document, but only the instructions say that. The app checks that the sources exist, not that they come from both.
- In test mode, the workflows only quote passages.
- `workflow_steps` shows owners and admins (through the database, not in the app) who started what kind of workflow and when, but not about what.
- One more container needs up to 2 GB of memory.
- The page had no automatic tests at first. Since 2026-12-24, browser tests check it (`frontend/e2e/workflows.spec.ts`).

## Alternatives

- **An agent that chooses its tools itself:** more flexible, but a sentence in a document could then make it call a tool. It would also be harder to limit and to test, and these three tasks do not
  need it.
- **LangGraph or a similar framework:** a new package for a fixed order of a few steps, with its own way to store data next to our row-level security.
- **Doing it inside the web request:** several AI requests take longer than a browser or a proxy waits, and closing the page would lose the work.
- **Using the existing worker:** no new container, but the process that opens uploaded files would then have the AI key.
