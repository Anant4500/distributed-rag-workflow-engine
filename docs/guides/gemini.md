# Using Google Gemini

The app works without this: the default provider is `fake`. Facts below were read from Google's public
pages on 2026-12-19 and **can change**, so check them yourself before each step.

## Before you start

Google's [terms](https://ai.google.dev/gemini-api/terms) for unpaid use say that prompts and responses
may be used to improve its products, that people may review them, and that you must not submit
sensitive, confidential or personal information. You must also be 18 or older, and offering the app to
users in the EEA, Switzerland or the UK requires the paid service.

Use only made-up sample documents.

## 1. Check that the free tier is available to you

Free access is not guaranteed. It depends on the model, your country and your account.

1. Sign in to [Google AI Studio](https://aistudio.google.com).
2. Open the [pricing page](https://ai.google.dev/gemini-api/docs/pricing), find `gemini-3.5-flash-lite` and
   confirm that "Free Tier" still says "Free of charge".
3. Check that the model is not listed as deprecated on the
   [deprecations page](https://ai.google.dev/gemini-api/docs/deprecations).
4. Open your [rate limits](https://aistudio.google.com/rate-limit) and note the real limits for this
   model: requests per minute, tokens per minute and requests per day. If it is missing or shows 0, you
   cannot use it for free; pick another Flash model and set `LLM_MODEL`.

## 2. Keep billing off

Billing belongs to the Google project, not to this app, and the app cannot turn it on. Use a project
**without** a billing account, and choose no paid plan when creating the key. If billing is ever linked
to that project, calls can cost money.

## 3. Configure the app

Create an API key in AI Studio yourself and put it only in your local `.env`, which Git ignores. Never
put it in chat, code, screenshots or the frontend.

```
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=<your key>
LLM_FREE_TIER=true
```

These have good defaults and are optional:

| Setting | Default | Meaning |
|---|---|---|
| `LLM_TIMEOUT_SECONDS` | 45 | Limit for the whole call, at most 120 |
| `LLM_THINKING_LEVEL` | low | `low`, `medium` or `high`. More takes longer and uses more tokens. Models before Gemini 3 refuse this setting |

**Your daily limit.** All organizations share your key. In Google AI Studio, look up the requests per day (RPD) of the model, and set
`LLM_REQUESTS_PER_DAY` a little lower. The default is 400 in 24 hours. Each organization may use 300 of them per day (`AI_REQUESTS_PER_DAY`): [ADR 0015](../decisions/0015-limits-and-safe-settings.md).

Optional, for cost estimates: copy the current prices per million tokens from the pricing page into
`LLM_INPUT_PRICE_PER_MILLION` and `LLM_OUTPUT_PRICE_PER_MILLION`.

**Why this model?** In [our first test](../benchmarks/gemini-first-use.md) it usually replied in 1 to 2 seconds. The larger
`gemini-3.8-flash` needed 28 to 59 seconds on the free tier, and half of its calls failed.

Apply it with `docker compose up -d --no-deps api workflow-worker`. Saving `.env` alone changes nothing. **From now on, questions really go to Google,
and so do workflows, which send whole documents.** Always restart both containers: if they disagree, workflows stop with an error and send nothing.

To test with made-up documents first, leave `LLM_PROVIDER=fake` and set only the key. Then use the script in the
[evaluation README](../../backend/scripts/eval/README.md#ask-a-real-model). It sends at most 50 requests in total.

## 4. Try it

As an owner or admin, upload a made-up document, tick "Allow external AI" and ask about it in Chat. The
yellow privacy warning must be visible.

| Message | Meaning |
|---|---|
| Usage limit is reached | Free quota used up, or our own `LLM_REQUESTS_PER_DAY`. Wait; the app does not try the same model again or switch to a paid plan |
| Your organization has used up its AI requests for today | `AI_REQUESTS_PER_DAY` is reached. Counting starts again at midnight UTC |
| Too many questions | More than 10 in a minute or 100 in a day by one person |
| Took too long | The limit for the whole call was reached. The request may still count for your quota |
| Not set up correctly | Wrong key or model name, or not available in your region |
| Could not be verified | The answer had a missing, wrong or broken citation, so it is not shown. It still counts for your quota |
| I could not find an answer | No searched document fits, or the model found no answer in them. If some documents are not allowed, the message says how many were left out |
| I did not search any documents | "Allow external AI" is off for all of them. Nothing was sent |

## Go back

Set `LLM_PROVIDER=fake` and run `docker compose up -d --no-deps api workflow-worker`. If a key may have leaked, delete it in AI
Studio.
