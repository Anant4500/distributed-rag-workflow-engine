# When are two questions the same?

**Result:** `ANSWER_CACHE=semantic` with a limit of 0.94 is the default. On 60 unseen pairs it recognized 18 of 30
reworded questions and made no wrong match. No language model was used, and nothing left the computer.

| Pairs | Same meaning: matched | Different: wrongly matched | Similarity alone, without the rules: wrong |
|---|---|---|---|
| Used to choose the rules (100) | 30 of 50 | 0 of 50 | 2 of 50 |
| **Unseen (60), measured once** | **18 of 30** | **0 of 30** | 3 of 30 |

Every question was also compared with every other one. Among the 5,611 other unseen combinations nothing matched.
Among the 18,236 older ones, nine did; read one by one, all of them ask the same.

## How it was done

1. 100 made-up pairs, half set aside. The rules were improved with the first half only.
2. The first final test **failed**: "What does error E-207 mean?" matched "What causes error E-207?". It was found by
   comparing all combinations; the 25 labelled "different" pairs of that half had no wrong match.
3. That half then helped to improve the rules: causes, and questions that only add a detail ("travel expenses").
4. 60 new pairs were written before these changes were measured. The frozen rules were run on them once.

## How much time a reused answer saves

Measured on 2026-12-21: the 48 answerable evaluation questions, 3 rounds, test mode. This is the app's own work, without a
model, the network and the login.

| `ANSWER_CACHE` | Situation | Median | 95% are faster than |
|---|---|---|---|
| `off` | every question | 36 ms | 41 ms |
| `semantic` | new question | 42 ms | 49 ms |
| `semantic` | same question again | 23 ms | 25 ms |
| `semantic` | same meaning, other words | 32 ms | 39 ms |

- **What is saved is the model.** Gemini needed a median of 1,594 ms and at most 29,865 ms in our
  [last 11 requests](passages.md#real-answers). A reused answer does not need it, and does not count for the daily limit.
- **What it costs:** about 6 ms for each question that is new.
- Both numbers were measured separately. A whole question with a real model, with and without the cache, was not timed.
- The rewording was always the same: "Please tell me: " before the question. That tests the speed and not how many
  rewordings are recognized, which is the table at the top.
- One question found no answer, so it was never kept: 6 of the 150 new ones are its repeats.

## Limits

- **Zero wrong matches in 30 does not mean never.** For pairs this tricky, the true rate could still be up to about 10%.
  Real questions are mostly less alike, so it should be lower, but that was not measured.
- One person, the AI assistant that also wrote the rules, wrote and labelled all pairs. No real users' questions.
- 12 of 30 rewordings are missed, such as "annual turnover" and "revenue per year". They cost one more model call.
- English only, and only for `BAAI/bge-small-en-v1.5`. Another embedding model needs a new limit.
- How often people really repeat questions, and so how many calls are saved, is not known.

## Repeat it

```powershell
cd backend
uv run python -m scripts.eval.match           # the 100 pairs used for choosing
uv run python -m scripts.eval.match --final   # the 60 others; no longer unseen
uv run python -m scripts.eval.reuse           # the times; needs PostgreSQL and Redis, sends nothing
```

Files: [pairs](../../backend/scripts/eval/question_pairs.jsonl), [older pairs](question-matching-tune.json),
[unseen pairs](question-matching-final-2.json), [the failed first test](question-matching-final-1-failed.json), [times](reuse-speed.json).
