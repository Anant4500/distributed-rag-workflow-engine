# ADR 0012 — A second check of each answer

- Status: implemented, **switched off** (`ANSWER_CHECK=off`). In [a measurement](../benchmarks/second-check.md) with the real Gemini, the
  first version found all 9 planted mistakes and changed no right answer, but missed the real mistake that it was built for, 3
  times of 3. The second version, described here, missed it again, and its measurement was stopped early. A reason was
  found in the passages: some start in the middle of a paragraph. [Corrected since](../benchmarks/passages.md), and the mistake did not come back in 3 answers. The check was not
  measured again.
- Date: 2026-12-21

## Problem

The citation check proves only that a cited passage exists. In [our test](../benchmarks/two-models.md) both models said that data on
*laptops* can be erased remotely, and cited a passage that says this about private *phones*. Better instructions did not
prevent it.

## Decision

After the citation check, the app splits the answer into numbered statements and sends them with the same passages to the model
that wrote it. For each statement, the model must

1. copy the words of the source,
2. say what they mean there, with "it" or "them" replaced by what it stands for, and
3. only then compare: YES or NO.

The app leaves out the statements with NO and says how many.

- **The app verifies each copy.** A YES whose words are not in the sources makes the whole reply unusable. The first version did not
  ask for a copy. It confirmed the model's own mistake.
- **The model thinks one level longer** than for the answer (`low` becomes `medium`).

- **The model never writes text for the user here.** Asking it to correct the answer could add new mistakes.
- **The reply must judge every statement exactly once.** Otherwise nothing of it is used.
- **Dependent statements go as well:** a sentence that starts with a word such as "they" after a removed one, and the rest of a
  paragraph if its first sentence is removed. Otherwise "full pay for six weeks" could stay without "in Germany".
- **Nothing with a source is left:** the user reads that no answer was found.
- **No verdict** (service failed, too slow, unreadable, or consent withdrawn meanwhile): the answer is shown with "Not
  double-checked", and is not kept for reuse. The check is not repeated, and the backup model is not asked.
- **The same company:** no other provider receives anything. If the backup wrote the answer, it also checks it.
- **Consent is read again** right before the second request, which contains the same passages.
- Reused answers were checked when they were new. The test mode only quotes, so it is not checked.

Migration `0008_answer_check` adds four columns to `usage_logs`: result, time and both token counts. All can be empty.

## Consequences

- Two requests per new answer instead of one. The free daily quota is used up twice as fast, and answers take longer: at most
  20 seconds more, within `LLM_TIMEOUT_SECONDS`.
- The app can verify the copy, but not the meaning (step 2) or the verdict. There it has to trust the model.
- On Groq's free plan, the check probably often fails: answer and check together can need more tokens than it allows per
  minute. This matters only if Groq wrote the answer as the backup.
- It makes wrong claims rarer. **It does not guarantee anything:** the model can miss its own mistake, or reject a right statement.
- A sentence with a right and a wrong half goes completely.
- The rules for dependent statements know only English words. After a removal, a remaining sentence can be without a citation if
  it stood in the removed one.
- It does not check whether a statement cites the right one of the given passages, only that one of them supports it.
- With the first version, about 1 in 9 checks failed for technical reasons on the free plan. Those answers would carry the warning.

## Alternatives

- **Compare words or numbers by program:** the laptop sentence has the same words as the source, so this finds nothing.
- **A second company as the checker:** may find other mistakes, but would receive every question. Only if the measurement shows that
  it is needed, and only after a decision by the owner of the project.
- **Reject the whole answer:** simple, but one wrong sentence would cost ten right ones.
