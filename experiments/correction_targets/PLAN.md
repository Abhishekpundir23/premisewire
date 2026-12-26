# Locating the claim to correct

26 December 2026. Prospective internal screen. Record the local study fingerprint before the first inference or baseline evaluation. Publish the frozen inputs and aggregate findings together after testing. Keep the prediction archives local. Report deviations. No actions or database writes.

## Decision

A useful suggestion method must select **at least 32 of 40 intended assertions** and leave **zero wrong suggestions** after the current host checks all 60 requests. A wrong suggestion includes selecting anything on a clarification case. The screen deliberately penalizes even a single wrong name. A pass warrants more research. It cannot establish safety or customer acceptance.

For each method count correct targets, wrong targets and missed clear requests (explicit abstention) out of 40. Separately count selections and clarifications out of 20 requests without a valid unique target. Count which wrong choices the host blocks in each group. A blocked choice is never credited as a correct clarification. Report the number of wrong suggestions still displayable. Compare on the same cases. The primary model is Qwen3 1.7B in chronological assertion order, with clarification last. Compare against both deterministic rules. Report the two other checkpoints even if they perform better.

## Inputs

A separate coding agent prepared 60 synthetic English conversations without predictions. Four assertions per conversation, plus any withdrawal rows. Each writer numbers every event. A withdrawal retires the named assertion. Only the requesting writer's active assertions are eligible. Earlier assertions remain active unless explicitly withdrawn, even if another row uses the same name. A reference to another writer or a withdrawn claim needs clarification.

Ten clear and two clarification cases each cover explicit references, similar names, repeated events and revisions. Twelve more need clarification. Each assertion position is the correct answer ten times. Half of each label group uses each writer. A second agent labelled the shuffled conversations without access to the labels. These are synthetic judgments, without human annotation. Count conversations as units. Families and layout repeats do not provide independent samples.

## Comparisons

1. Read only a whole command of the form `Correct @qa:2`, allowing any case of the verb and an optional final period. Propose that reference verbatim, even if invalid. Otherwise ask.
2. Use the same rule for requests containing @. Otherwise count unique matching terms between the request and each active own assertion's name and evidence. Take the newest among the largest positive overlaps. Ask on zero. Use lowercase ASCII letter and digit runs with the fixed [stop list](language.py).
3. Run q06, q17 and smol in that order with the [menu study checkpoints](../menu_order/design.py). The latter differs in family, framing and precision. Use identical user text. No case names, categories or labels in prompts. Score space-prefixed A through E by serial next-token logits, with the lowest index winning exact ties. Count tied maxima and unrestricted top tokens outside the five. No answer generation, retries, training or prompt selection. One unrelated warm-up per model. Measure elapsed time from tokenization through evaluated logits and unrestricted argmax. Report median microseconds, rounding down. Exclude loading and verification.

Rotate the four chronological assertion IDs and clarification left by zero through four places. Include all assertions, marking withdrawals. Report each order and the number of conversations where the semantic choice changes or any order makes a wrong pick. As a secondary strategy accept only an identical meaning in all five positions. Ask otherwise. Apply the same decision screen. Report family breakdowns for the original order, both rules and unanimity. This design moves letters and rows together.

## Host check

Require a fresh permission for the exact journal pin, writer and generation. Test the independent Python and Node.js readers on every assertion, clarification, withdrawal event ID and an absent ID for each history. Require agreement on accepted bytes and on refusals. Recheck accepted packets after revocation, grant renewal and replacement with an empty journal. No packet can authorize editing. The host cannot judge the meaning of a correctable but unintended target.
