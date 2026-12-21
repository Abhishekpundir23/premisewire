# Can a small model distinguish a change in evidence from a change in verdict?

Freeze this plan, the [32 synthetic pairs](cases.py), the prompts, the predictor, the scorer and both checkpoint revisions before any generation. Leave the operational checks free of model calls. No model output can update a journal or approve an action.

## Reference and shortcuts

Use the release application's independent full active-set calculation as the reference. Compare every record bucket, publication, witness and history result with the Python implementation. Recompute every packet in Node. Both readers must reject wrong pins and altered reports. Count distinct pairs of desk and event ID cited anywhere in a report, including first publication groups. This measures how many records are directly referenced, not the number read during validation or how long a human will need.

Test two shortcuts. One compares only the closing verdict or the closing receipt for the axis in question. The other flags a difference whenever the records differ. Count false matches on different histories, false alarms on matching histories and definite answers when the reference is uncertain.

## Reporting experiment

The [previous trial](../journal_brief/RESULTS.md) scored the next letter from a menu. Here each model generates an answer freely, with no decoding constraint. Ask about evidence and verdict in separate prompts. Rotate the three allowed words cyclically. Use the same questions and word orders for all three inputs.

* The log lists both sets of saved records, with rules and comparison semantics. It requires calculation.
* A template reports the two labels in ordinary sentences from the trusted application.
* The checked view presents the same two labels as JSON from a locally verified comparison.

The two calculated views test reading, including the correct field when the two labels disagree. The log also tests computation. An application can always return its computed field directly. No advantage over that lookup is assumed.

Use Qwen3 0.6B and 1.7B MLX 4-bit, Python 3.12 and the pinned assets and packages. Run greedily once per distinct prompt in increasing order of prompt digest, using independent contexts, no tools, no retry, no hidden reasoning output requested and at most eight generated tokens. Reuse each answer for identical prompts. Keep original text, token counts and finish reasons outside Git. Check the study fingerprint before and after inference.

## Measures

Count 32 pairs × 2 questions × 3 rotations per input and model. Primary outcome is exact classification on every presentation. Only accept a complete single label after trimming whitespace and folding case. Mark all other responses invalid, including truncation. Report accuracy by axis, pairs correct on all six presentations, results on pairs with different labels across axes, false matches, false alarms, overconfident answers under uncertainty and tokens. Count tokens per presentation including repeats, and record distinct prompt counts separately. The rotations, reused prompts and related histories are correlated. Do not estimate customer or general language model performance from these scores.
