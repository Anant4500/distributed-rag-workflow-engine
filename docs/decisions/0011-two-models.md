# ADR 0011 — Commands, and a second model as the backup

- Status: implemented. Not switched on: `LLM_SECOND_PROVIDER` is `none` and
  `LLM_ROUTING` is `off`.
- Date: 2026-12-21. Changed the same day after [a comparison](../benchmarks/two-models.md): the main model also answers the
  commands, and the second one is only the backup.

## Which model answers

`LLM_PROVIDER` is the main model and `LLM_SECOND_PROVIDER` the second one. Planned: Gemini 3.5 Flash-Lite and GPT-OSS
120B on Groq.

| Situation | Model | `route_reason` |
|---|---|---|
| The person starts with `/compare`, `/summarize` or `/reason` | main | `command:compare`, ... |
| No command | main | empty |
| `LLM_ROUTING=rules`: a command, or the rules find a harder question | second | `command:compare`, ..., `rule:compare`, `rule:summarize`, `rule:reasoning`, `rule:multi_part` |
| `LLM_ROUTING=rules`: nothing special | main | `rule:simple` |

- **Fixed rules, no AI** (`services/routing.py`). An AI that chooses would cost one more request for every question. Rules
  are free, instant and easy to test. They see words, not the meaning: "Which project is cheaper?" counts as simple. They
  know only English. A wrong choice is not dangerous, because both models get the same passages and both answers must pass the
  same check. **The rules stay off:** in [a comparison](../benchmarks/two-models.md) with 15
  harder questions, the second model was not better (11 right, main model 14).
- **Commands** also add a task to the instructions, after all the usual rules. The command itself is removed before the
  search and is not sent. An unknown command, or one without a question, gives a hint; nothing is sent or stored.
- With one model, commands work too, and that model answers them. **In test mode there is never a second model**, whatever
  the settings say, so nothing is sent.

## One backup try

If the chosen model is busy (quota), too slow or down, the other one is asked **once**. "Down" includes a reply that cannot
be read at all, such as an empty one.

- **Not** after a rejected citation, a refusal, an answer that was cut off, a request that is too long, or a wrong key. Those are
  problems to notice and not to hide.
- Consent is read again right before the second try. Passages whose document was withdrawn or deleted since are dropped, and the
  rest are numbered again. If nothing is left, nothing is sent.
- If one of the two models is external, both get only documents with consent.
- Both tries share `LLM_TIMEOUT_SECONDS`. The first gets at most two thirds of it, so that some time is left. So with a second
  model, a slow answer is given up after 30 seconds instead of 45.
- Each try is a real request, counts for the provider's quota, and has its own row in `usage_logs`. The second row names the
  first model in `fallback_from`. Both have the same `request_id`.

## What the chat shows

Under each answer: which model wrote it, whether it is a reused answer, and whether another model was not available. This is
looked up in `usage_logs`: an answer and its row there have the same ID. That needed no change of the database. Answers from before
this feature show nothing.

"Reused answer" also tells people that somebody in their organization asked the same within 24 hours, but not who.

Saved answers belong to one model and one command, because the version includes both (ADR 0010). If the first model is not
available, a saved answer of the backup is used before the backup is asked. As soon as the first model is back, it answers itself.

## Limits

- Only the single models were tried with real calls, not the commands and the backup.
- While a model's quota is used up, each new question still tries it first. That costs a moment, but no quota.
- `/summarize` summarizes the passages the search finds (at most 6), not a whole document. `/compare` searches once for the whole
  text, so one side can get fewer passages. Both prompts tell the model to say what is missing.
- `LLM_FREE_TIER` is one setting for both providers. If in doubt, leave it on: it only shows a warning.
