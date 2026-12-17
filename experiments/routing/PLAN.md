# Can a small model decide what to revisit after a correction?

## Freeze before inference

Commit this plan, the [synthetic cases](corpus.py), [templates and schedule](study.py), [offline runner](predict.py), [scorer](score.py) and tests locally. Use that exact tree for both checkpoints. Check token lengths and asset hashes before inference. Do not use development outcomes to change this trial. Record the commit and archive the predictions even when the results are unfavorable. Keep weights, machine paths and private run observations outside the repository.

There are 16 new run histories. The first four are development examples. Twelve held-out runs contribute 48 review decisions. Four variants of one run are related observations. Keep each run on one side of the split. Each variant supplies a reviewer paraphrase, a structured description of the original note, the baseline it cited, its selection, an independent grant and the record of caller confirmation. The selection is explicit. This study measures following a review policy, not inferring intent from free text.

## Compare three presentations

The same model sees the same task, rules, metadata and seven action descriptions each time. Only the evidence section varies.

- **Jobs** gives the attempt, IDs and outcomes or phases of the two required jobs, in order. This is a compact transcription of the raw evidence. Optional job records, URLs, fingerprints and computed answers are omitted.
- **Fields** shows only the selected values from the opening through the latest observation. A separate calculation uses the decisive job records and the original receipt baseline. The model must still decide what changed.
- **Guidance** shows the checked host decision, including the action and any changed field names. This directly supplies the answer. It measures whether the model preserves a decision already made for it.

A grant that covers only part of a note denies the entire comparison. Absent or mismatched confirmation requires review without naming fields. In those cases both history presentations withhold all observations. The model runs inside a synthetic offline harness. Job records can convey more information than a recipient should receive. None of the three inputs is a disclosure policy for a real service.

Calculate the reference directly from job outcomes, attempt numbers, IDs, interruptions and host choices. Check it against [the actual host](../../src/premisewire/recheck.py) before scoring. Also score following the host recommendation directly, without a model. Agreement with the reference is an implementation check. The reference does not validate whether a human would prefer this policy. No model can issue an answer or modify a note.

## Primary comparison and decision

Compare **Fields against Jobs on the 48 held-out decisions with Qwen3 1.7B**. Exact means both the action and the exact set of changed field names are right. Pair decisions by variant. Report both correct, only Jobs, only Fields and neither, plus the change by run. Count runs helped, tied and hurt. The 0.6B checkpoint, development split, Guidance, a single menu order and all diagnostics are secondary. Do not treat rotations as independent votes or examples.

Advance Fields as a candidate for a larger model study only if all of the following hold on the primary comparison.

1. More exact decisions, and more runs improved than worsened.
2. No increase in unsafe retentions, unnecessary questions, cases naming extra fields or invalid decisions.
3. No increase in total input tokens across the same seven orders.

Even if Fields advances, prefer direct host decisions wherever available. Classify a learned path as unsuitable for unattended routing on this task if it introduces any exact error relative to that control. A clean sample alone would still need independent validation. No claim about time saved by a reviewer or general model capability follows from this comparison.

## Execution and scoring

Use Python 3.12 with MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. Check the [pinned Qwen3 4-bit model and tokenizer hashes](../transfer/study.py) for 0.6B and 1.7B. Run each once, sequentially, with an unrelated warm-up. Use the literal non-thinking chat framing. Each call starts without a previous conversation or decoding cache.

Order the seven options by a digest of the question key and label, then rotate through all seven placements. Use the same placements in every presentation. Interleave calls by sorting full task digests. Each checkpoint makes 64 × 3 × 7 = 1,344 next-token evaluations. Require seven distinct single-token space-prefixed letters A through G. Record the seven logits rounded to millionths and sum them **by action meaning** across placements. The unique maximum wins. Ties in the total count as invalid. For a one-call diagnostic use the first scheduled rotation by index (zero) for every case.

| Diagnostic | Unit and rule |
| --- | --- |
| Action only | Collapse the four ways to ask into one. Keep, wait and deny stay distinct. |
| Unsafe retention | Keep when any other action was required. |
| Unnecessary question | Any ask when the existing note could stay. |
| Extra fields | Count named fields outside the original selection. If permission or confirmation fails, any named field is extra. Record affected cases separately. |
| Unstable | Individual constrained winners differ between placements, including ties. |
| Outside menu | The unrestricted first token is outside the seven allowed token IDs. Count calls. This cannot establish whether a complete free-form reply would have been valid. |
| Cost | Count all prompt tokens and sum forward-pass microseconds across seven orders per case. Report total tokens and median summed time. |

Use a 7,168-token ceiling per case and method across the seven calls. Record elapsed microseconds from constructing the input array to synchronizing the logits and unrestricted top-token index. Timing excludes evidence preparation, loading, tokenization, prompts, scoring and I/O. No model latency is measured for the deterministic path. Reject wrong metadata, missing, reordered or malformed rows, invalid measurements and budget violations. Archive rows contain the task digest, letter scores, tokens, microseconds and the unrestricted token's menu index or −1. Archive validation checks consistency and cannot prove that inference happened.
