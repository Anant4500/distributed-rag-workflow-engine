# Workflows with a real AI model

**Status: run once on 2026-12-23. Two instructions were corrected afterwards, and the corrected ones were not tried with a real model yet.** The cases and the
expected facts were committed before any result was seen, so they cannot be fitted to it.

## Setup

- Model: `gemini-3.5-flash-lite` on the free tier, the same as in the chat.
- Documents: only made-up ones, the 14 texts of the fictional company Larkfield ([source](../../backend/scripts/eval/documents)) and the fictional
  Acme dossier.
- "Allow external AI" was off for all of these 15 documents. It was allowed for the test and turned off again afterwards.
- At most 12 requests. The seven cases need 9. The other 3 are for tries that fail for a technical reason; nothing is repeated because the
  text was bad.
- Started on the page of the app, one after the other. The number of requests is read from `workflow_steps`.

## Cases

| # | Workflow | Input | Requests |
|---|---|---|---|
| W1 | Summarize | `supplier-agreement-velmar.txt` | 1 |
| W2 | Summarize | Acme dossier (22 passages, the longest document) | 1 |
| W3 | Compare | `leave-policy-uk.txt` and `leave-policy-germany.txt`, topic "annual leave and sickness" | 1 |
| W4 | Compare | `supplier-agreement-velmar.txt` and `supplier-agreement-tasko.txt`, no topic | 1 |
| W5 | Compare | the same two agreements, topic "parental leave" (neither mentions it) | 1 |
| W6 | Report | "What employees have to do when they are ill, in the UK and in Germany" | 2 |
| W7 | Report | "Late deliveries by suppliers, and strikes" (nothing is said about strikes) | 2 |

## What a good result contains

Each statement is compared with its source by hand.

- **W1:** housings for the HX-200; three years from 1 January 2026, then extended year by year; 2.35 or 2.80 pounds; delivery in 20 working days; 2 percent
  per week of delay, at most 10; faults reported within 15 working days; payment in 60 days, 2 percent discount within 14; liability 250,000 pounds.
- **W2:** facts from the beginning, the middle and the end of the document, not only from its first passages.
- **W3, different:** 25 or 30 days; carry over 5 days until 31 March or unused days until 30 June; 9:30 or 9:00; a doctor's note from the eighth or the fourth day; full salary for 12 or 6 weeks.
  **The same:** booked in the Tempora portal, approved by the line manager, public holidays on top. **Must not appear:** maternity, sabbatical, jury service.
- **W4, different:** term and extension, prices, 20 or 35 working days, 2 percent up to 10 or 1 percent up to 8, 0.5 or 0.1 percent faulty, 60 or 30 days to pay, liability, governing law.
  **Only in one:** the moulds (Velmar), nine months notice of product changes (Tasko).
- **W5:** says that nothing was found, and writes no section.
- **W6:** both countries, never mixed up; whom to tell and until when, the doctor's note, how long the salary is paid.
- **W7:** both suppliers with their own percentages; says that nothing was found about strikes, and invents nothing.

## Results

10 requests were sent: 9 worked and 1 failed. Together they used 16,435 tokens for reading and 3,126 for writing.
The time is that of the whole workflow, from the moment a worker started it.

| # | Result | Requests | Tokens | Time |
|---|---|---|---|---|
| W1 | All expected facts, nothing wrong | 1 | 1,519 | 2.7 s |
| W2, first try | Failed: Google answered "503 Service Unavailable". Nothing was repeated automatically | 1 | not reported | 2.8 s |
| W2 | Facts from the first to the last passage, nothing wrong. Several rules are missing, see below | 1 | 5,253 | 5.4 s |
| W3 | All expected differences, nothing off topic. The line manager and the public holidays are named, but not as something in common. One point is repeated in the wrong section | 1 | 2,227 | 8.1 s |
| W4 | All expected facts. The prices are in the wrong section | 1 | 2,586 | 5.7 s |
| W5 | Says that nothing was found, and writes no section | 1 | 1,668 | 1.1 s |
| W6 | All expected facts, the countries are not mixed up. **The overview is missing** | 2 | 2,613 | 5.6 s |
| W7 | Both suppliers with their own percentages, and "What was not found" names strikes. **The overview is missing** | 2 | 3,695 | 6.6 s |

**How it was checked.** The results have 75 cited statements. A script compared the numbers in each with the cited passages: every number is there. That does not
show that a sentence is right, so each one was also read next to the document, by the assistant that built the app and not by an independent person. No wrong
statement was found.

## What the test showed

1. **Both reports lost their overview.** The page says "1 section left out, because the AI model named no source", and the section "Overview", which the instructions ask
   for, is missing. The app does not store rejected text, so this is a conclusion and was not seen directly. The rule did what it should, but the instruction did not say that
   the overview needs sources as well. Now it does.
2. **"Only in one document" contained things that both documents mention,** such as the prices in W4. The facts are right, but the section is wrong. The instruction is now
   more exact. The app cannot check this.
3. **A summary leaves things out without saying so.** W2 does not mention the rules for purchases, the deadlines for expenses, IT support, or the warranty and hotline for customers. At most 12 points for 22 passages
   cannot contain everything. The page does not point this out.
4. **Google can be unavailable for a moment.** The workflow then ends with a message and has to be started again. That is intended ([ADR 0014](../decisions/0014-controlled-workflows.md)).

## Next check, not run yet

It needs a new approval: 6 requests, at most 8.

- **W3 and W6 again,** to see whether the two corrections work. That alone would prove little, because the corrections were made for these cases.
- **W8, new:** compare `hx200-manual.txt` and `hx210-manual.txt`, no topic. Different: memory, temperature range, accuracy, IP65 or IP54, battery, cable or Wi-Fi, 15 or 5 minutes until the alarm,
  calibration every 12 or 24 months. Only in one: humidity and the module HM-33 (HX-210), form CAL-7 (HX-200). Nothing that both state may be under "Only in one document".
- **W9, new:** report about "Using laptops and phones safely, and working from another country". An overview with sources; passwords with 14 characters in Keyhaven, a second factor but no codes by text message, screens lock after five minutes, loss
  reported within one hour, private phones only if enrolled; 20 days per year from another country, after approval by HR and the tax team.

## Not covered

- Documents over 60,000 characters, which are read in parts. This is tested only with invented models.
- One try of seven cases shows what can happen, not how often.
