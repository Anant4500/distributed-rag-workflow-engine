# Using Groq (GPT-OSS 120B)

The app works without this: the default provider is `fake`. It was [tried with 17 real
requests](../benchmarks/two-models.md): 15 answers, all with valid citations, and 2 closed connections. Facts below were read from Groq's public pages on 2026-12-21
and **can change**, so check them yourself first.

## Before you start

Groq's [data page](https://console.groq.com/docs/your-data) says:

- Questions and answers are not kept by default. They may be stored for up to 30 days, or longer if the law
  requires it, to investigate errors or misuse. **Zero Data Retention** in the Data Controls settings turns this off.
- Stored data is in the United States.
- Numbers about your usage are always kept, but not the texts.

This is what Groq says; the app cannot check it. Use only made-up sample documents.

## 1. Account and key

1. Sign up at [console.groq.com](https://console.groq.com) and stay on the **Free** plan. Do not add a payment card.
2. Turn on Zero Data Retention under Settings, Data Controls.
3. Check your own [limits](https://console.groq.com/settings/limits). Published for `openai/gpt-oss-120b` on the Free
   plan: 10 requests and 8,000 tokens per minute, 100 requests and 200,000 tokens per day.
4. Create an API key yourself and put it only in your local `.env`, which Git ignores. Never put it in chat, code,
   screenshots or the frontend.

**What the limits mean for us:** a question with its passages used up to 1,900 tokens in our Gemini tests, and up to
4,096 more are reserved for the answer. One question fits, but only one to a few per minute. We do not know yet
whether Groq counts the reserved tokens or only the used ones.

## 2. Configure the app

```
LLM_PROVIDER=groq
GROQ_API_KEY=<your key>
LLM_FREE_TIER=true
```

| Setting | Default | Meaning |
|---|---|---|
| `GROQ_MODEL` | openai/gpt-oss-120b | Another model may need other settings |
| `GROQ_REASONING_EFFORT` | medium | `low`, `medium` or `high`. More takes longer and uses more tokens |
| `LLM_TIMEOUT_SECONDS` | 45 | Limit for the whole call, for every provider |

`GROQ_REQUESTS_PER_DAY` is our own limit for the whole app, 90 in 24 hours, a little less than the free plan allows.

For cost estimates, use `GROQ_INPUT_PRICE_PER_MILLION` and `GROQ_OUTPUT_PRICE_PER_MILLION`.

Apply it with `docker compose up -d --no-deps api workflow-worker`. **From now on, questions really go to Groq.** A key alone sends
nothing. Documents still need "Allow external AI".

The messages in the chat are the same as [for Gemini](gemini.md#4-try-it). One more: "too long for the AI model" means
that the request alone is larger than the model or your plan allows.

## Use it together with Gemini

Read [the Gemini guide](gemini.md) as well, because then **questions can go to both companies**.

```
LLM_PROVIDER=gemini
LLM_SECOND_PROVIDER=groq
```

Both keys must be set. Gemini answers everything, and Groq is asked only if Gemini is busy, too slow or down.
`LLM_ROUTING=rules` sends commands and questions with words such as "compare" or "why" to Groq, but [that did not
help](../benchmarks/two-models.md) in our test. How it works: [ADR 0011](../decisions/0011-two-models.md).

## Go back

Set `LLM_PROVIDER=fake` and run the same command. If a key may have leaked, delete it in the Groq console.
