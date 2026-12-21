# Cutting at paragraphs, and titles in the search

**Status: kept, by decision of the owner**, although it misses the rule that was fixed before by 1 of 48 answers. Afterwards,
[real answers](#real-answers) had no mistake in a small test.

Measured on 2026-12-21 with dataset `524f74587ded` (60 questions, no language model, one computer). "Today" is version 3 of the
cutting.

- **A, cutting:** a passage consists of whole paragraphs. Before, 20 of 25 later passages of the test documents started inside one,
  such as "Company data on them can be erased", [without the phones](second-check.md#what-the-model-was-given).
- **B, titles:** the vector of each later passage is made from the document's title and the text. Stored and shown is only the text.

## Results of the normal search (`vector`)

| | Today | A | B | **A and B** |
|---|---|---|---|---|
| Answers among the first 6 (of 48) | 45 | 44 | 45 | **45** |
| Of these, also similar enough to be sent | 45 | 44 | 45 | **44** |
| Tune / test split, Recall@6 | 0.958 / 0.917 | 0.875 / 0.958 | 0.958 / 0.917 | **0.958 / 0.917** |
| Tune / test split, MRR@6 | 0.755 / 0.713 | 0.736 / 0.701 | 0.770 / 0.722 | **0.779 / 0.719** |
| Unrelated passages per unanswerable question, tune / test | 5.3 / 4.0 | 5.2 / 4.0 | 5.3 / 4.0 | **5.3 / 4.0** |
| Passages that start inside a paragraph | 20 of 25 | 0 of 20 | 20 of 25 | **0 of 20** |

Median time per search: 7.0 ms today, 7.4 ms with A and B.

"Answers" counts Recall@6 times 24 questions per split. A question that needs two passages counts half for each.

| Resetting the HX-200 | Today | A and B |
|---|---|---|
| "How do I reset the HX-200 to its factory settings?" | place 6 | **place 1** |
| The same question about both devices: the HX-200 | place 10, not sent | **place 2** |
| The same question about both devices: the HX-210 | place 5 | **place 1** |

## The rule, and how it went

| Fixed before measuring | A and B |
|---|---|
| At least as many right passages as today | **Missed by one:** 45 found as today, but 44 sent |
| Not more unrelated passages for unanswerable questions | Met |
| Almost no passage starts inside a paragraph | Met: 0 |
| The reset steps of the HX-200 are found | Met |

No variant meets all four. The lost answer is "Who is Ines Albrecht?" (tune split). Before, a passage happened to start with the
sentence about this person. Now the sentence is at the end of a long paragraph about other things, and the similarity is 0.42. The
limit is 0.5. The app would say that it found no answer.

Nothing was adjusted after seeing these numbers.

## Other modes

With A and B, `hybrid` finds 1.000 / 0.917 instead of 0.958 / 0.958 (Recall@6, tune / test). Its MRR is 0.939 / 0.753 instead of 0.842 /
0.802. Together that is the same number of answers. The keyword search itself does not know the titles.

## Real answers

11 real requests to Gemini 3.5 Flash-Lite on 2026-12-21, of a limit of 12, after the decision. The same 9 questions as in
[the test before](two-models.md#follow-up-titles-and-clearer-instructions). The instructions did not change in between. The security
question H07 was asked 3 times, as decided beforehand, because it had been wrong in all 3 answers so far.

| | Before | With the new passages |
|---|---|---|
| Right | 7 of 9 | **9 of 9** |
| H07: "Data on laptops can be erased remotely" | wrong | **not said, 3 times of 3** |
| F03: resetting both devices | not answered | **both right** |
| Rejected citations, technical failures | 0 | 0 |
| Time: median / longest | 1.3 s / 7.2 s | 1.6 s / 29.9 s |

For the 9 answers with facts, each fact was looked up in the passage that is cited for it: all 27 different ones are there. For F05 and
F06 the app now says that it found no answer. Before, the answer said that the documents do not state it. Both count as right.

**What this does not show:** that wrong claims are gone. It is one mistake of one kind, in 11 answers. One slow answer took almost 30
seconds, which with a backup model is about the time after which the backup is asked.

## Limits

- One question more or less can be luck. The test split was used for several comparisons, so it is no longer independent.
- All documents are about one made-up company, in clean plain text. **PDF files often have no empty lines between paragraphs.** Then
  the app still cuts at lines and sentences.
- A long paragraph after a very short start of a passage (under 200 characters) is still cut inside.
- The real answers were graded by the AI assistant that wrote the code, not blind, and 9 questions are few.

Raw results: [today](passages-v3.json), [A](passages-v4-cut.json), [B](passages-v3-title.json), [A and B](passages-v4-title.json), real answers
[1](passages-answers-1.json), [2](passages-answers-2.json), [3](passages-answers-3.json).
