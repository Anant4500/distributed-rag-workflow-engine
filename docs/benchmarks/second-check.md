# Does the second check find wrong claims?

The numbers are for its **first version**. A [second version](#second-version) failed as well. The search for the reason
found [a mistake in how our app cuts documents](#what-the-model-was-given).

**Result: not reliably. It stays off** (`ANSWER_CHECK=off`). It found all 9 planted mistakes, but **none of the 3 real ones**. The rule
was fixed before the first request, and needed all 3.

27 real requests to Gemini 3.5 Flash-Lite on 2026-12-21, on made-up documents, free plan, thinking level `low`. The current version:
[ADR 0012](../decisions/0012-second-check.md).

| 24 answers | Needed | Result |
|---|---|---|
| Answers with a mistake that were caught | at least 10 of 12 | **9 of 12** |
| Real mistakes that were caught | 3 of 3 | **0 of 3** |
| Right answers that were changed | at most 1 of 12 | **0 of 12** |
| Right statements removed from wrong answers | not part of the rule | 0 |
| Time: median / longest | not part of the rule | 1.6 s / 13.8 s |
| Tokens per check, on average | not part of the rule | 1,838 in, 68 out |

**3 of 27 requests failed for technical reasons** (2 times HTTP 503, 1 time more than 15 seconds). They were asked once more, as
allowed. In the app, these answers would be marked "Not double-checked". 3 of the 30 approved requests were not used.

## What it found and what it missed

- **Found:** wrong numbers and people, invented additions, a rule of one country given for the other, mixed-up suppliers. For
  these, the wrong words are not in the sources, or the title shows that they belong to something else.
- **Missed, 3 times:** "Company data on laptops can be erased remotely." The document says "Company data on *them*", right after a
  sentence about private phones. The model wrote "laptops". Part of the reason is
  [the passage that it was given](#what-the-model-was-given).

## Second version

It must copy the words of the source, explain them, and only then compare. It was meant to be measured with 44 answers, but
**was stopped after 10 of 50 approved requests**: the first laptop mistake (R01) was missed again, and the rule needed all 3. Google's
service was also overloaded.

| Result | Answers |
|---|---|
| Mistake missed | R01 |
| Right answer changed | C05: one right sentence was removed |
| Right answer not changed | C02, C04 |
| Technical failure (5 times HTTP 503, once more than 20 seconds) | C01, C03, C06, C07, R02, R03 |

For R01 it copied the right sentence, "Company data on them can be erased remotely", and then explained it as "company data on
laptops". The other 34 answers, with all 20 new ones, were not tried. So this says little about other mistakes.

## What the model was given

A long document is cut into passages that overlap a little. The app lets a passage start at any sentence, also in the middle of a
paragraph. The second passage in all three laptop cases starts like this:

> Company data on them can be erased remotely. Private laptops may only use the guest network.

There "them" can only be understood as laptops. The third passage contained the whole paragraph with the phones, so the right
answer was possible, but our app made the mistake likely: when the answer was written, and again in the check.

**20 of the 25 later passages** of the 14 made-up documents start inside a paragraph. This was [corrected afterwards](passages.md).
The mistake did not come back in [3 new answers](passages.md#real-answers).

## Limits

- 24 answers about one fictional company, in English, checked once.
- The 3 real mistakes are the same mistake in three answers, so they say little about other mistakes of this kind.
- The 9 planted mistakes were written by the author of the check, and are probably easier than real ones.
- The laptop mistake was known while the instructions were written, and was still missed.

Raw results: [1](second-check.json), [2: the three failed ones](second-check-retry.json), second version
[3](second-check-2.json), [4](second-check-2b.json). How to repeat it:
[evaluation guide](../../backend/scripts/eval/README.md#measure-the-second-check-of-answers).
