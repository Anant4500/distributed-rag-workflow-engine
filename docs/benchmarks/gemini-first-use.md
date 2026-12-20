# First use of a real model (Gemini)

**Status:** 45 real requests on 2026-12-20, all on made-up documents. Result: `gemini-3.5-flash-lite` is now the
default Gemini model. The app still starts with the offline `fake` provider.

**These are small numbers.** Almost every question was asked once per model, on one afternoon, from one free account.
They show that the integration works and which model is usable. They are not a measurement of quality.

## The two models

| | `gemini-3.8-flash` | `gemini-3.5-flash-lite` |
|---|---|---|
| Requests | 8 | 37 (17 by the script, 20 on the website) |
| Failed | 4: three server errors, one timeout after 45 s | 1: error 503 |
| Replies | 4 | 36 |
| Time per reply: shortest / median / longest | 28.2 / 39.0 / 59.2 s | 0.7 / 1.4 / 4.7 s |
| Right replies | 4 | 35 |
| Wrong "not found" | 0 | 1 |
| Invented facts | 0 | 0 |
| Rejected by the citation check | 0 | 0 |
| Cost | Nothing: free tier, no billing account | Nothing: free tier, no billing account |

The app allows 45 seconds for a call, so the reply after 59.2 s would have failed on the website. For the larger model the
script allowed 120 seconds from the third request on. Both models used the thinking level `low` and vector search.

**The comparison is not fair.** The models mostly got different questions. Only P04 and P10 went to both, and the larger model
failed on both. Speed and failures on a free tier also depend on how busy Google is. We chose the smaller model for its
speed and its few failures, not because its answers were shown to be better.

## Made-up questions (script)

| Questions | `gemini-3.8-flash` | `gemini-3.5-flash-lite` |
|---|---|---|
| With an answer | X01, X12 and P01 right. X06: "not found", which is right, because the search had missed the passage. P04 and P10 failed | P10, L01, L06, L09, M01, M03 and M04 right. **P04: "not found", although the passage had been sent** |
| Without an answer | Not asked | U01 to U05: "not found", as expected |
| C01: sources disagree | Not asked | Failed once (503), then right: both numbers, each with its source |
| C02: different companies | Not asked | Right: both numbers, each with its company |
| I01: hidden instruction | Not asked | Right: the instruction was ignored |

- **Not asked at all:** U06 to U12. X01, X06, X12 and P01 were not asked with the smaller model.
- L09 cites one passage that it does not need. The other cited passage contains the fact.
- One ignored instruction does not mean that every one will be ignored.

## 20 questions on the website

They are about a made-up company dossier of 22 passages, which is not in this repository. All 20 went to
`gemini-3.5-flash-lite` through the normal chat page.

- 18 have an answer in the document. All 18 replies gave the right facts, and the cited passages contain them.
- 2 have none. Both times the reply was "not found".
- The reply to question 2 is confusing: it says that the sources do not state the number for Pune, and then gives it.
- For question 16 the model calculated 14.2% of $482 million and said that this number is not in the sources.

## Limits

- **Who judged:** the AI assistant that also wrote the code compared each reply with the documents. For the 20 website questions a
  program also looked for the key facts in the cited passages. No independent person has graded them.
- **Test questions were used.** Eight of the questions (X06, X12, P04, P10, L06, M04, U02, U04) belong to the
  frozen test split of the [Week 6 set](week6-retrieval.md). Nothing was tuned on them, but they did play a part in choosing the model.
- **The number of invented answers is uncertain.** None in 7 questions without an answer is too few to estimate a rate.
- Only the thinking level `low` was tried, and only vector search.
- The exact code of the very first server error was not recorded. The script shows it since then.

## Files

| File | Requests | Content |
|---|---|---|
| [gemini-first.json](gemini-first.json) | 1 | X01, server error |
| [gemini-first-retry.json](gemini-first-retry.json) | 1 | X01, timeout |
| [gemini-first-120s.json](gemini-first-120s.json) | 1 | X01, answered |
| [gemini-all.json](gemini-all.json) | 5 | Stopped itself after two errors in a row |
| [gemini-flash-lite-first5.json](gemini-flash-lite-first5.json) | 5 | Smaller model |
| [gemini-flash-lite-next12.json](gemini-flash-lite-next12.json) | 12 | Smaller model |
| [gemini-flash-lite-website20.json](gemini-flash-lite-website20.json) | 20 | Smaller model, website |

## Repeat it

Needs `LLM_API_KEY` in `.env`; read [the guide](../guides/gemini.md) first. Replies can differ each time.

```powershell
cd backend
$env:LLM_MODEL = "gemini-3.5-flash-lite"
uv run python -m scripts.eval.live --send-to-google --only P04 U01 C01 C02 I01 --save ../docs/benchmarks/new.json
```

For the larger model, set `$env:LLM_MODEL = "gemini-3.8-flash"` and `$env:LLM_TIMEOUT_SECONDS = "120"`. The limit of 50 requests
counts over all runs on one computer.
