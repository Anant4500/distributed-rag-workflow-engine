# ADR 0010 — Reusing answers

Status: implemented. `ANSWER_CACHE` is `semantic` by default, because it made no wrong match on unseen questions
([measurements](../benchmarks/question-matching.md)).

## Why

The same questions come again and again. Calling the model each time costs seconds and uses up the provider's
daily limit. A reused answer takes [about 23 to 32 ms](../benchmarks/question-matching.md#how-much-time-a-reused-answer-saves). So a verified answer is kept for a while and reused inside the same organization.

## What happens to a question

1. Look for the same question: equal except for capitals, spaces and final `.`, `?` or `!`.
2. With `semantic`, look for the saved question with the closest meaning. It is used only if
   - the similarity is at least `ANSWER_CACHE_MIN_SIMILARITY` (0.94), **and**
   - all numbers, codes and decisive words ("not", "before", "highest", ...) are the same, **and**
   - they do not ask for different things ("who" and "when", a meaning and a cause), **and**
   - neither only adds a detail to the other ("expenses" and "travel expenses").
3. Otherwise search and ask the model as before. Keep the answer if its citations were verified.

Similarity alone is not enough. "Who can approve remote work?" and "Who cannot approve remote work?" reach 0.93, more
than "headcount" and "number of employees" (0.87). A missed reuse costs one request; a wrong one gives a wrong answer.

## Keeping organizations apart

Redis has no row-level security. So there are three independent checks:

1. Each organization has its own keys. Its ID comes from the checked membership, not from the browser's word.
2. Each entry names its organization, which is compared again.
3. The cited passages are looked up in PostgreSQL, under row-level security, before the answer is used.

All members of an organization share answers, because they may all search the same documents. They cannot see who asked
or what was asked, but a very quick answer can hint that somebody asked something similar.

## Never an outdated answer

Each entry belongs to a **version**: a hash of the searchable documents, the provider, the model, the instructions with
the command, how long the model thinks, whether answers are checked twice, and the search settings. The documents are read from the database for every question, so no code can forget to announce a
change. After an upload, a deletion, a change of consent or new processing, the version differs and old entries are
not found. The version is compared again before saving, in case something changed while the model was answering.

Deleting a document or withdrawing its consent also removes the organization's saved answers from Redis at once.

## What is stored

The answer, the IDs of its passages, and the question as a hash, a vector, its decisive words and hashes of its
other words. Not the question itself, but somebody with access to Redis could guess common words. For 24 hours, with at most 200 answers per organization. "Not found" and failed answers are never stored.

`usage_logs.cache_result` tells `exact`, `semantic`, `miss` or `error` (NULL: switched off), and `cache_similarity` how
close the closest saved question was. `route_reason` and `fallback_from` belong to
[commands and the backup model](0011-two-models.md).

## If Redis is down

Questions are answered as before. Each access gives up after 0.25 seconds.

## Known limits

- `semantic` compares only questions in plain English letters and up to 300 characters. The default embedding model does
  not know other languages. Two such questions must be the same to share an answer.
- The rules are lists of English words and not complete. A name that differs is caught only by the similarity.
- Many rewordings are missed (12 of 30 in the test), such as "headcount" for "number of employees".
- "How does IT work?" and "How does it work?" count as the same question.
- Two people asking the same new question at the same moment both call the model.
- An answer to `/summarize` is reused only for `/summarize`, because the instructions are part of the version.
- Deleting a chat does not remove its answers from the cache. They stay up to 24 hours.
- Redis holds answers as readable text. In production it must not be reachable from outside and needs a password.
