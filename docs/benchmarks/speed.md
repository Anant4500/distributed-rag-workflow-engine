# How fast Evidoc is, and what was made faster

Measured on 2 January 2027 in a laboratory, not with real visitors. The old and the new version ran next to each other and were measured in turns.

**Environment:** Docker Desktop on Windows, x86. Every container had the limits of `docker-compose.production.yml`, and all of them together 2 processor cores. The real `frontend/Caddyfile` served the finished website, but without HTTPS. Test mode, so without waiting for an AI model. The browser was Edge on the same computer.

**Data, all made up:** 40 organizations, 1,475 documents with 29,300 passages, 80,000 logged questions. The measured organization has 500 documents, 9,800 passages, 200 members and 60,000 logged questions. That is far more than a demo needs.

## What changed

| | Before | After |
|---|---|---|
| Dashboard, 30 days | 848 ms | **194 ms** |
| Dashboard, 90 days | 1,226 ms | **383 ms** |
| Dashboard of an organization with only 513 questions | 20 ms | 15 ms |
| A chat with 100 messages on its way to the browser | 190 KB | 17 KB here, 21 to 64 KB with more natural texts |
| The same chat on a phone, largest part visible | 4.0 s | **2.4 s** |
| First page for a new visitor on a phone | 2.3 s | **2.0 s** |
| Members page on a phone: how much it jumps (CLS, good is below 0.1) | 0.58 to 0.96 | **0** |

Medians: 40 requests each for the dashboard, 9 page loads each for the chat and the members page, 15 for the first page. The "phone" is a browser that is slowed down 4 times, with 1.6 Mbit/s and a delay of 150 ms.

- **Dashboard:** five queries each sorted all questions again. Now it is one query, and it sorts in the order of plain bytes. The answers are the same, byte for byte.
- **Compression:** the web server compresses answers to GET. Answers to POST stay as they are, because all secrets are in those.
- **First page:** it waited up to half a second to see whether somebody is signed in. Now it waits only in a browser where somebody was signed in before. For that, the browser remembers one word, and not who it was. People who are signed in when this version arrives can see the first page for a moment, once.
- **Members page:** its four parts appear together.

## Everything else

All other answers took 4 to 14 ms, a new question 74 ms, and the same question again 18 ms, before as well as after. With 10 people at once, without a pause, a question took about 0.5 seconds. No page asks for the same thing twice. Typing and clicking was usually answered within 16 to 48 ms, and once it took 0.8 seconds. That did not happen again in 18 more tries.

## Tried, and not used

- **A separate file for the pages behind the sign-in.** Visitors on a phone would have saved 0.2 seconds, but people who are signed in would have waited 0.1 seconds longer. When the file was announced in advance, it was the other way round.
- **Storing vectors inside the rows of the table.** The search itself is 5 times as fast (6 instead of 31 ms), and a new question takes 54 instead of 78 ms. But it needs a migration that writes the table again, it makes no difference with 10 people at once, and a real AI model takes seconds. It is worth another look if organizations get far more than 10,000 passages.
- **Another number of threads for the search model.** No clear difference.

## Limits

- A computer on a desk, not the real server with its ARM processor, HTTPS and real distances.
- On the phone, some runs took about 0.4 seconds longer, in both versions. Probably other programs were the reason.
- The first page moves a little when its fonts arrive (CLS 0.04 instead of 0.00), because it is visible earlier.
- On the members page, the first part used to appear a little earlier on a phone (2.2 instead of 2.6 seconds), and the last one later (2.7 instead of 2.4).
- What real visitors experience was not measured. Nothing in the app collects that.
