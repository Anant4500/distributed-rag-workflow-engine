# Change log of the evaluation dataset

Version names are the fingerprints that `scripts.eval.run` prints. Documents never changed.

| Version | Change | Used for |
|---|---|---|
| `6bdb41437b0d` | First version | First vector-only runs, not saved |
| `7561f2ce8561` | U06 reworded (details below) | **Saved baseline** in `docs/benchmarks/week6-baseline.json` |
| `2190b8fe36af` | 12 corrections from the manual review | Nothing: no search was run on it |
| `524f74587ded` | M01 reworded | **Final dataset.** Baseline in `docs/benchmarks/week6-baseline-final.json` |

## `524f74587ded`: M01

Made after the first baseline, approved by the project owner. Split: tune. The quotes did not change.

- Before: "Compare the operating temperature range of the HX-200 and the HX-210."
- After: "Compare the temperature measuring range of the HX-200 and the HX-210."
- Reason: the manuals state what the devices measure, not the temperatures in which they may be operated.

## `2190b8fe36af`: corrections after the manual review

These were made **after** the first baseline had been seen. The reasons concern validity; no search was run
to choose or check them. IDs, types, splits and the number of questions are unchanged.

| ID | Split | Before | After | Reason |
|---|---|---|---|---|
| X02 | test | What should I do about E-112? | What does error E-112 indicate? | Asks what the code indicates, which the passage states, instead of what to do about it. |
| X03 | tune | Which supplier has contract SA-1207?<br>Quote: "under contract number SA-1207" | (question unchanged)<br>Quote: "Tasko Electronics supplies humidity sensor modules for the HX-210 under contract number SA-1207." | The old quote held only the contract number. The new one is the full sentence, which names the supplier. |
| X04 | test | What is SA-1180 about? | Which contract number is listed in the Velmar agreement? | "What is ... about?" was vague. The contract number is now the answer. |
| X05 | tune | Which firmware closes LFS-2025-08? | Which vulnerability does the firmware release close? | Asks for the vulnerability instead of the firmware version, which the quote does not name. |
| X07 | tune | What is form CAL-7 for? | Where should form CAL-7 be sent? | Asks for something the passage states: where the form goes. |
| X10 | test | What is the Roost app used for?<br>Quote: "Reserve one in the Roost app" | What can be reserved through the Roost app?<br>Quote: "Desks are not assigned. Reserve one in the Roost app" | Old question and quote did not say what is reserved. The new quote names desks. |
| X11 | tune | What is port 8883 needed for? | Which port should be allowed for outgoing traffic? | Asks for the port itself instead of its purpose. |
| X14 | test | Which battery type is CR2477 and what uses it? | What type of battery powers the HX-200? | The old wording asked two questions and already contained the answer. |
| P05 | tune | Somebody stole my notebook computer from the train. What now? | How quickly must I report a stolen company laptop? | Asks for the deadline, which the passage states, instead of an open "What now?" |
| P11 | tune | Does the firm cover language lessons? | Does the company cover English or German language classes? | Names the languages that the passage covers. |
| P12 | test | Can I plug in my Tesla at the office? | What charging facilities are available for electric cars at the Leeds office? | Names the office and the facility instead of a car brand. |
| P14 | test | Is it possible to fly in a more comfortable seat on long trips? | When is premium economy permitted for business travel? | Asks for the exact condition that the passage states. |

Quotes were changed only for X03 and X10, as requested in the review. Both still point to the same chunk as
before, so the set of relevant chunks is the same for all 60 questions.

## `7561f2ce8561`: U06

Made after the first run and before the review. Split: test.

- Before: "Does Larkfield offer a company pension, and how much does it contribute?"
- After: "How much does Larkfield contribute to the pension of its employees?"
- Reason: one document mentions pension contributions, so the first half could be answered.
