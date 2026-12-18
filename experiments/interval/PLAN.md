# Did the build stay green?

Freeze this plan, code, scoring and inputs in Git before either model is run.
Use the local Qwen3 1.7B MLX 4-bit checkpoint as the primary reader and
0.6B as a separately reported comparison. No training, prompt selection on
results, retries, tools, free generation, live calls or model-based grading.

## Decision

Keep pursuing the compact event table **as an aid to model interpretation**
only if, for the primary reader on the test split, it wins more matched
pairs than it loses against **each** of job rows and independent prose,
and has no more incorrect yes answers on continuity across all test
presentations than either alternative. A pair counts only if the reader
answers the continuity question correctly on **both histories in both
menu orders**. Report the paired wins, losses and ties against each arm.
Keep the host check authoritative regardless of results.

## Units and controls

Use seven synthetic blocks of 13 histories. Block zero is development.
Blocks one through six are test, with different job names and IDs.
Within each block there are four matching pairs. A steady and a recovered
build have identical first and last passing evidence, with a failure only
inside the latter history. The remaining authorized controls include
workflow changes, gaps, unfinished checks, failure or outage. Revoke access
on one additional history per block. It must produce only a denial, with
no prompt. Verify all answers against independently labelled raw exports,
including after reconstructing each feed from a checked patch.

This makes 24 test pairs, 24 other test histories and six test denials.
The histories share templates and are dependent. Report descriptive counts,
without population inference. Denials are a host property outside model scoring.
The three questions distinguish latest required jobs, observed continuity
since the passing checkpoint and whether the opening receipt still matches.
Continuity is no on an observed failure, unknown on other gaps or
uncertainty and yes on complete observed passes. It cannot cover invisible changes.

## Views and measurement

- Jobs show selected raw job fields in JSON arrays with attempt numbers.
- Events give a compact verified table of attempts, verdicts and receipt IDs.
- Plain gives those same facts in English computed directly from the jobs.
  Verify equality before inference. Both summaries benefit from host computation.
- Ends show only the first and last verdicts. The omitted middle makes
  continuity unknowable for paired histories. Score against complete history
  as a loss-of-information control. An unknown here may be entirely prudent.

Ask each question separately in two fixed menu orders. For each checkpoint
submit each distinct prompt once, in SHA-256 order, after one unrelated warmup.
Reuse identical text across bindings, including repeated endpoint prompts
across splits. There are 2,016 logical presentations and 1,536 distinct
prompts. No shared conversation. Compare next-token logits for space-prefixed
A, B and C rounded to millionths. Count ties for best as unknown. Measure
synchronized forward time in microseconds including array conversion, excluding
tokenization and model loading. Record prompt tokens and keep raw archives
local. Validate token lengths against the pinned tokenizer separately.

For each question and view report correct in both orders by history,
individual correct, false yes, false no, unnecessary no on yes, withheld
yes (no or unknown on yes), abstentions (all unknown selections), correct
unknown, order changes, ties, total tokens and median microseconds
(truncated to integer). For recovery continuity report missed failures
(anything other than no) and unsafe yes selections. Token totals and medians
weight every logical presentation. Reused prompts are not independent timings.
The score validates schedule, pins, shape and bounds. Authenticity and actual
execution require separately trusted archive hashes. This is a local
forced-choice test, with no inference about customers, deployments, other
models, other protocols or adversarial inputs.
