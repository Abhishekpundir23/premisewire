# Reading the destination of a correction

## Question and scope

In the [previous reporting task](../retelling/RESULTS.md), the larger checkpoint returned the old status in the event field on all 12 held-out status changes supplied through the review tool. That task also required a revision, a vocabulary conversion and an independent live-verdict judgment. This experiment asks only for the value **immediately after** a recorded change. It supplies the same literal labels in the record and the answer vocabulary. No model decides what is current, whether to grant access, or which evidence may be shown.

Before either model runs, commit this plan, the [cases](corpus.py), [presentation code](study.py), [runner](predict.py), [scorer](score.py), [Python reader](../../src/premisewire/review_direction.py) and tests. Use a clean export of that tree. Verify the study digest on Python 3.11–3.14 and both checkpoint and tokenizer hashes before inference. No prompt tuning, retry or adaptation to development results. Retain the unedited synthetic generations locally. Record hashes and aggregate findings in the repository.

## Pairs and controls

Eight blocks use event revisions 3 through 10. The first two blocks are diagnostic development cases. Hold out the other six. Each block covers both directions of all three unordered status combinations among `supported`, `refuted` and `unknown`, plus a receipt expiry and its artificial reverse. A pair uses the same opaque note ID, field and revision. Only its values swap. The split is by revision block. The value vocabulary repeats by design.

For 48 status examples and 8 expiries, construct fresh job histories, open the note immediately before the change, verify the explanation against the feed and compare the values with an independent calculation from required jobs and attempts. A later attempt returns to the original build status. All prompts contain only the transition. A valid original receipt cannot become current again in this monotone feed once it expires. The eight reverse receipt examples swap only the two displayed booleans. They test reading order and carry no verified history. Report those separately from actual expiries.

Each model receives four presentations per example. The same prompt specifies all encodings and the same answer vocabulary. Use compact JSON preserving member order, with a fixed envelope carrying the ID, revision and field. A serializer that sorts the keys would invalidate the comparison.

| Arm | Example `change` | Role |
| --- | --- | --- |
| `pair` | `["supported","refuted"]` | Positional representation |
| `named` | `{"before":"supported","after":"refuted"}` | Explicit labels, same value order |
| `reordered` | `{"after":"refuted","before":"supported"}` | Same labels, opposite key order |
| `destination` | `{"after":"refuted"}` | Host already selected the answer |

The direct control reads the second value of the checked change without a model. Abort the study if it disagrees with the job calculation or the designated mirror. The destination-only arm measures copying a preselected answer. It tests no transition search.

## Primary decision

For Qwen3 1.7B on the **18 held-out status pairs**, count a positional success only when the model answers both directions correctly. Count a named success only when it answers both directions correctly under **both** key orders. Compare on the same pairs. Report both successful, only positional, only named and neither. This conservative test makes four demands on the named representation and two on the positional one. Also give each individual order the same two-direction comparison for interpretation.

Advance named fields for an optional model view only if the robust named count exceeds the positional count and neither key order increases source copies or invalid replies across the same 36 transitions. Any direction error rules out trusting unchecked proposals. A clean trial would still require independent replication. Keep the positional wire format stable and use the deterministic host for delivery. The smaller checkpoint, single answers, receipt controls, token use and development results are secondary. These repeated syntax tests are descriptive. They provide no independent estimate of customer outcomes or performance on general conversation.

## Execution and scoring

Use Python 3.12 with MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1 and the [pinned local 4-bit assets](../transfer/study.py). Run Qwen3 0.6B then 1.7B, one unrelated warm-up per checkpoint, greedy unrestricted generation, no shared history or cache, literal non-thinking chat framing. Sort all 256 prompts per checkpoint by SHA-256 of case key, arm and prompt text. Cap input at 256 tokens and output at 12 generated tokens. Record complete text, counts including any terminal token reported by the runner and the finish reason.

Trim outer space, tab, carriage return and line feed only. An exact lowercase destination is `correct`. Copying the old value is `source`. A third valid status is `other`. All other responses are `invalid`, including quoted labels, extra prose and answers from the wrong field vocabulary. Count key-order flips when exactly one named order is correct for the same transition. Report input and generated token totals separately from record bytes. Do not infer a protocol speedup or a reduction in service costs from these counts.
