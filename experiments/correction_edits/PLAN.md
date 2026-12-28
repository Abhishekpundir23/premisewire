# Can another assistant use an approved correction?

28 December 2026. Freeze the inputs, prompts, model assets, runner, peer and
scorer before model calls. No earlier rankings informed the answers for
these 64 cases. These are newly authored synthetic combinations held out
from prompt development. They share templates and vocabulary. No claim
about inclusion in a model's training set is possible.

## First verify the actual change

Use eight pairs of similar tasks. Cross QA's original pass or fail with
the presence or absence of independent agreement from Audit, and a reversal
or withdrawal. Include a nearby task and vary the publication order.
There are 16 cases each with a final supported, refuted, conflicting or
unknown result. A withdrawal with independent agreement leaves the verdict
unchanged in 16 cases. The other 48 change it.

For each case save a real review, preview the change, refuse an unapproved
and a revoked attempt and then approve it. Lose the reply. Reopen both
databases, require a duplicate confirmation and independently verify the
exact result and journal boundaries in Python and Node.js. Each verifier
must reject the opening alone, a changed generation and different evidence.
Compare to a separate dictionary keyed by source and task. That rule starts
with the intended structured inputs. It gets no credit for interpreting
language. Reject any disagreement before running models.

## Matched reading task

Use Qwen3 1.7B as primary. Repeat with Qwen3 0.6B and SmolLM2 1.7B Instruct,
using the [previously pinned assets](../menu_order/design.py) and offline
MLX runner. Give the model the applicable rule and three initial reports
followed by QA's explicit change in natural language. The three arms are:

- Conversation alone.
- Operations adds a checked restatement of just the removal and replacement,
  without the resulting verdict. This tests the value of explicit operations.
- Answer gives the conversation plus the final verified status. This tests
  reading an answer already supplied. It cannot show independent reasoning.

Use the same four choices in all arms. The primary layout presents supported,
refuted, conflict and unknown in that order. Rotate the meanings through
all four letters for a sensitivity check. Shuffle cases with seed 84001.
Within each case and rotation, cycle the starting arm by their summed index.
Run serially without cross-prompt cache. Rank only the next token for the
four space-prefixed letters. Break an exact maximum tie by the first letter
and count ties and unrestricted top tokens outside the four. No generation,
prompt tuning or network calls during ranking.

## Outcomes

The primary comparison pairs Operations with Conversation at rotation zero
on the 64 cases. Count correct answers, gains, losses, stale answers (the
old verdict on changed cases), unnecessary changes on unchanged cases,
correct unknown answers on cases with no reports and false unknown answers
on the other cases. Report the Answer comparison separately. A useful
signal for further testing requires more correct answers with fewer stale
answers and no increase in unnecessary changes. Only a checked result is
eligible to drive the demonstration.

Report accuracy by rotation, cases where the selected meaning changes and
cases correct in all four layouts. Rotations are repeated measures. Record
input token counts, elapsed microseconds from tokenization through scoring
after one warm-up, and MLX peak allocated bytes for the process. Loading,
database work, verification and the prompt renderer are outside the clock.
Neither device allocation nor the timings measure end-to-end app performance.

Keep the local ranking files out of Git. Publish the plan, synthetic
generator, replay checks and aggregate outcomes, including negative results.
