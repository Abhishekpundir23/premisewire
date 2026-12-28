# Should a model relay an approved correction?

28 December 2026 · [Frozen plan](PLAN.md) · [Runnable workflow](../../docs/correction-edit.md)

**Display the verified result directly.** On the primary layout Qwen3 1.7B
answered 24 of 64 questions correctly with the conversation alone and 25
with a checked description of the edit. It fixed eight mistakes and
introduced seven. It repeated fewer stale answers but changed twice as
many answers that should have stayed the same. None of the three models
met the planned criterion for pursuing this prompt.

The two independent readers and a simple dictionary each got 64 of 64
right from structured inputs. The value of the workflow here is the
review, commit and recovery record. This comparison shows no accuracy
advantage over a dictionary given the same intended operations.

## What actually happened to the claims

Each [case](cases.py) starts with three reports. QA reverses or withdraws
one of them. For example, if QA and Audit both say the same job passed,
withdrawing QA's report still leaves support. A reversal leaves a conflict.
If Audit covered only a neighboring job, the same withdrawal leaves no
answer for the original job.

All 64 [replays](replay.py) refused an unapproved attempt and a revoked
writer. After approval each lost its confirmation, reopened the databases
and recovered a duplicate without a second publication. Python and
[Node.js](peer.mjs) reconstructed the answer from one complete commit.
Both rejected the opening alone, a changed permission generation and
different evidence in every case. Each final status occurred 16 times.

## Reading the same conversation

The first layout fixes A through D to supported, refuted, conflict and
unknown. Operations adds the checked removal and any replacement. Answer
instead supplies the final verdict to the reader. Gains and losses pair
each condition with Conversation on the same cases.

| Model | Input | Correct /64 | Gained | Lost | Stale /48 | Unnecessary changes /16 | Correct unknown /16 | False unknown /48 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | Conversation | 24 | 0 | 0 | 11 | 5 | 0 | 2 |
| Qwen3 1.7B | Operations | 25 | 8 | 7 | 4 | 10 | 4 | 6 |
| Qwen3 1.7B | Answer | 54 | 30 | 0 | 4 | 1 | 16 | 0 |
| Qwen3 0.6B | Conversation | 16 | 0 | 0 | 24 | 8 | 0 | 0 |
| Qwen3 0.6B | Operations | 16 | 0 | 0 | 24 | 8 | 0 | 0 |
| Qwen3 0.6B | Answer | 36 | 20 | 0 | 8 | 5 | 10 | 0 |
| SmolLM2 1.7B Instruct | Conversation | 21 | 0 | 0 | 21 | 1 | 0 | 0 |
| SmolLM2 1.7B Instruct | Operations | 23 | 9 | 7 | 15 | 5 | 0 | 0 |
| SmolLM2 1.7B Instruct | Answer | 45 | 24 | 0 | 12 | 0 | 0 | 0 |

Qwen3 1.7B missed all 16 conflicts with Operations, splitting its answers
evenly between supported and refuted. Even with the verified answer in
the prompt, it missed nine conflicts and one supported case. Copying an
answer is a separate source of error. The Answer scores give no evidence
of independent reasoning.

## Sensitivity and cost

Each row covers 64 cases in four layouts. The layouts repeat the same
examples. Changed counts cases where the chosen **meaning** varies.
Always counts cases correct in all four layouts. Outside counts unrestricted
top tokens outside the four allowed letters. Ties count equal highest
scores among allowed letters, resolved in letter order. Both use all 256
rankings per row. Tokens and elapsed time are medians over those rankings.

| Model | Input | Correct by layout /64 | Changed /64 | Always /64 | Outside /256 | Ties /256 | Tokens | ms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | Conversation | 24, 24, 29, 26 | 49 | 6 | 137 | 5 | 139 | 48.72 |
| Qwen3 1.7B | Operations | 25, 30, 28, 30 | 47 | 8 | 195 | 3 | 159 | 52.71 |
| Qwen3 1.7B | Answer | 54, 44, 53, 47 | 22 | 41 | 116 | 3 | 149 | 52.07 |
| Qwen3 0.6B | Conversation | 16, 20, 22, 24 | 36 | 13 | 126 | 5 | 139 | 18.59 |
| Qwen3 0.6B | Operations | 16, 17, 20, 25 | 29 | 12 | 134 | 8 | 159 | 19.49 |
| Qwen3 0.6B | Answer | 36, 49, 58, 48 | 31 | 30 | 78 | 3 | 149 | 19.23 |
| SmolLM2 1.7B Instruct | Conversation | 21, 12, 24, 12 | 64 | 0 | 0 | 48 | 164 | 71.16 |
| SmolLM2 1.7B Instruct | Operations | 23, 16, 21, 15 | 64 | 0 | 0 | 65 | 188 | 73.24 |
| SmolLM2 1.7B Instruct | Answer | 45, 20, 56, 45 | 57 | 7 | 0 | 32 | 176 | 72.06 |

Peak MLX allocations were 1,178,103,996 bytes for Qwen3 1.7B,
488,429,400 for Qwen3 0.6B and 3,561,558,228 for SmolLM2. Each ran
in its own process on a shared Apple M5 with 16 GiB of memory. Timing
covers tokenization through next-token scoring after warm-up. It excludes
loading, prompt construction and database checks. These measurements
cannot establish whole-application memory needs or performance on a
low-end PC.

An independent local scorer reconstructed and checked the 2,304 prompt
rankings and every aggregate. These were constrained letter choices on
synthetic, related examples. The high outside counts and sensitivity to
the answer order limit what we can infer about free-form chat. No model
selected a claim, granted permission or changed a record.

## Reproduce

Run the deterministic study with Python and Node.js 22 or later.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_edits
```

For the optional rankings use the [pinned local assets](../menu_order/design.py)
and [package versions](../correction_targets/language.py). Set `MODEL` to
the matching local directory and `PRIVATE` to an existing private folder
outside the checkout. Repeat with `q06` and `smol` and their own directories.
The [runner](predict.py) verifies the inputs before scoring. Keep the local
rankings private. Device timings and peak allocation may vary.

```sh
export PYTHONPATH=src
study=685050a9f2227df11b842819af11ea008cacfcc0c7eac205a5e54f3dce2602fc
model=q17
python3 -m experiments.correction_edits.predict "$model" "$MODEL" "$study" > "$PRIVATE/$model.json"
python3 -m experiments.correction_edits.score "$model" "$PRIVATE/$model.json"
```
