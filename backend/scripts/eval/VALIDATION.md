# Validation report, dataset `524f74587ded`

**Status: final**, approved by the project owner on 2026-12-19 for the next stage: a new vector-only baseline.

**Result:** every expected passage exists and supports its label. One wording problem was found and corrected
(F1); F2 to F7 are points to know about.

## How it was checked

- **By script, all 60 questions:** each quote occurs exactly once in its document and completely inside at
  least one chunk; IDs, types and splits equal the original version.
- **By reading, all 48 answerable questions:** the quote was compared with the question, in its sentence.
- **By searching all 14 documents:** for competing statements, and for answers to U01 to U12.

Claude did this, and Claude also wrote the documents and questions. It is a careful check, not an independent
one. Only the owner's manual review is independent.

## Expected passages

All 54 quotes exist. All 13 revised questions are supported.

- **X03:** the source does establish the supplier: "Tasko Electronics supplies humidity sensor modules for the
  HX-210 under contract number SA-1207."
- **X10:** the new quote names what is reserved: desks.
- **M01:** the quotes are "measures from -40 to 70 degrees Celsius" (HX-200) and "measures from -20 to 60
  degrees Celsius" (HX-210). They state the measuring range directly.
- Many quotes are deliberately short and do not repeat the product or country. The label also names the
  document, and both must match.

## Cross-document ambiguity

No contradiction was found. Look-alike documents give different values for different products, countries or
suppliers, which is intended; those questions name the one they mean. X11, X04 and X05 no longer contain a
code, but stay unambiguous in this collection: it has one port, one Velmar contract and one vulnerability.

## Findings

| | Questions | Finding | Proposal |
|---|---|---|---|
| F1 | M01 (tune) | Asked for the **operating** temperature range, but the manuals state what the devices **measure** | **Resolved:** now asks for the temperature measuring range. Quotes unchanged |
| F2 | X05 (tune) | "The firmware release" does not say which of five. Only 4.1.3 closes a vulnerability, so the answer is still unique | Keep |
| F3 | X07 (tune) | The passage says to send the logger *with* form CAL-7 to the laboratory. An accredited laboratory is also allowed, but the form is only mentioned for Larkfield's own | Keep |
| F4 | X06 (test) | The quote lacks "humidity sensor", which is in the same sentence just before it | Keep; a longer quote would change test ground truth |
| F5 | X09 (tune), P10 (test) | X09: only one role is stated, owner of the follow-up actions, no job title. P10: the rule allows public information only; that customer data is not public is an inference | Keep |
| F6 | L04, L08, M04 (test); L07, M03 (tune) | A relevant chunk does not name its country, product or supplier; only the document's title does. The label is right, but the app does not put file names into the prompt, so a model could not be sure which one it is about | Keep the labels. Consider it as a separate, later improvement |
| F7 | M05 (tune) | Other passages help too: the battery must be at least 40% charged, and version 3 must go to 4.2 first. They add conditions and do not contradict | Keep |

**Less variety than the type names suggest.** Types were kept, because the split is frozen:

- X04, X05, X11 and X14 no longer contain the code, so they test exact-term search less. Ten "exact"
  questions still contain a code or a name.
- P05, P11, P12 and P14 now share important words with their passage, so they are easier than real
  paraphrases.

The table by type must be read with this in mind.

## Unanswerable questions

For U01 to U12, no answer was found in any of the 14 documents. The closest text for each is listed in
[REVIEW.md](REVIEW.md). U06 was not changed again.

## Split

Frozen and unchanged: 30 tune and 30 test, with the same IDs and types in each. Corrections: 7 in tune (X03,
X05, X07, X11, P05, P11, M01) and 6 in test (X02, X04, X10, X14, P12, P14).

## The saved baseline is no longer comparable

It belongs to `7561f2ce8561`. Twelve questions now have other words, so their vectors and ranks can differ.
Different scores would say nothing about the search. X03 alone cannot change a score: same question, same
relevant chunk.

A new vector-only baseline on this dataset was therefore needed before comparing anything with keyword or
hybrid search. It is in `docs/benchmarks/week6-baseline-final.json`. The old one stays as a record.
