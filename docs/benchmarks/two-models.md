# Is GPT-OSS 120B better for harder questions?

**Result: not in this test. Automatic routing stays off** (`LLM_ROUTING=off`). The rule was fixed before the first call:
GPT-OSS needed at least 2 more right answers. It had 3 fewer.

32 real requests on 2026-12-21, on made-up documents, free plans, no commands used.

| 15 harder questions | Gemini 3.5 Flash-Lite | GPT-OSS 120B on Groq |
|---|---|---|
| Right | **14** | **11** |
| Not right | H07 | H04, H06, H07, H12 |
| Rejected by the citation check | 0 | 0 |
| Time per answer: median / longest | 2.0 s / 27.1 s | 1.3 s / 1.9 s |
| Calls that failed for technical reasons | 0 of 15 | 2 of 17 (connection closed after 15 s) |
| Output tokens in total | 2,346 | 7,225 |

The two failed calls were asked once more, as allowed. 8 of the 40 approved requests were not used.

## What was wrong

| Question | Model | Problem |
|---|---|---|
| H04, H12: sick pay | GPT-OSS | Did not see that one rule is for Germany. **Mostly our app's fault, see below** |
| H06: outage | GPT-OSS | Left out that no readings were lost |
| H07: security rules | both | Said that data on *laptops* can be erased remotely. The document says this about private phones. GPT-OSS also added "even if it is powered off" |

The mistake in H07 is partly our app's fault too: [one passage started in the middle of the paragraph](second-check.md#what-the-model-was-given),
without the phones.

**H07 matters most:** both answers passed the citation check. It proves only that the cited passage exists, not that the
passage says the same.

## A weakness of our app

A long document is split into passages, and only the first one contains its title. The passage with the German sick pay rule names
neither Germany nor its file. GPT-OSS said so, as our instructions ask. Gemini assigned the rule to Germany without
evidence, and was right. Under the fixed rules this counts for Gemini, although the caution was reasonable.

Without H04 and H12, it is 12 of 13 for Gemini and 11 of 13 for GPT-OSS. The decision would be the same. The check
before the test only looked whether the needed quotes are found, and missed this.

**Changed after this test:** every passage is now sent with the title of its document, and the instructions say to keep facts
with the thing they are about. The same weakness affects the search: it does not
find how to reset the HX-200, because that passage does not name the device ([changed since](passages.md)).

## Follow-up: titles and clearer instructions

9 real requests to Gemini 3.5 Flash-Lite on 2026-12-21, after the change: 3 questions from above and 6 new ones, of a limit of 12.
**7 of 9 right, no rejected citations, no technical failures**, median 1.3 s, longest 7.2 s.

| Question | Result |
|---|---|
| H04, H12: sick pay | Right, as before the change |
| **H07: security rules** | **Still wrong.** Again says that data on laptops can be erased remotely. The document says "Company data on them", right after a sentence about private phones |
| F01, F02, F04: country or supplier only in the title | Right, each fact with the right country or supplier |
| F05, F06: a rule that applies only to others | Right: says that the documents do not state it |
| **F03: reset of both devices** | **Not answered.** The steps for the HX-210 were sent, but Gemini replied "not found" instead of answering that part. The search did not find the steps for the HX-200 |

**What this shows:** instructions alone do not stop a wrong claim with a valid citation. A [second check](second-check.md) did not find
this one either. **What it does not show:** that titles
made Gemini better. It had H04 and H12 right before, and the new questions were not asked without titles. GPT-OSS, which had
those two wrong, was not asked again. The answers were graded by the same AI assistant, and not blind.

Raw results: [follow-up](titles-follow-up.json). H07 and F03 were right [after a change of the passages](passages.md#real-answers).

## Limits

- 15 questions, asked once. Small differences can be luck.
- The AI assistant that wrote the documents' questions and the code also graded the answers. The sheet named no models, but the
  answers to H01, and those to H03 and H12 from GPT-OSS, were seen with the model's name. The style can also give a model away.
- Only the reasoning effort `medium` was tried, and not the commands `/compare`, `/summarize` and `/reason`.
- Speed and failures on free plans change from hour to hour.

Files: [answers to read](two-models-sheet.md), [grades](two-models-grades.json), raw results
[1](two-models-first.json), [2](two-models-rest.json), [3](two-models-retry-H03.json), [4](two-models-retry-H12.json).
How to repeat it: [evaluation guide](../../backend/scripts/eval/README.md#compare-two-real-models).
