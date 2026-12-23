# Workflows with a real AI model

**Status: prepared, not run yet. No request was sent.** The cases and the expected facts below were written down on 2026-12-23, before
any result was seen, so they cannot be fitted to it.

## Setup

- Model: `gemini-3.5-flash-lite` on the free tier, the same as in the chat.
- Documents: only made-up ones, the 14 texts of the fictional company Larkfield ([source](../../backend/scripts/eval/documents)) and the fictional
  Acme dossier.
- "Allow external AI" is off for all of these 15 documents today. An owner or admin has to allow it before the test, and it is turned off again
  afterwards.
- At most 12 requests. The seven cases need 9. The other 3 are for tries that fail for a technical reason; nothing is repeated because the
  text was bad.
- Started by hand on the page, one after the other. The number of requests is read from `workflow_steps`.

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

## Not covered

- Documents over 60,000 characters, which are read in parts. This is tested only with invented models.
- One try of seven cases shows what can happen, not how often.
