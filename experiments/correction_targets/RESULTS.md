# Which result did the writer mean?

**Ask the writer to confirm an exact claim.** In 60 synthetic conversations the primary model selected a claim on all 20 requests that needed clarification. Host checks blocked eight of those choices. The other twelve referred to real, active assertions by the right writer. The host had no way to tell that the request was unclear.

For example, a tester reports both automatic and manual saves on a phone. The tester then asks to revise the phone draft save test. The [word overlap rule](language.py) selects the manual test because it matches three words (draft, save, phone) while the automatic test matches two (draft, phone). Either phone result is still eligible. A reviewer could instead ask which kind of save the tester meant.

[Try a read-only example](../../docs/correction-target.md) · [Study plan](PLAN.md) · [Conversations](cases.json) · [Scoring](score.py)

## What worked?

The [decision rule](PLAN.md#decision) required at least 32 correct suggestions on 40 clear requests and zero wrong suggestions left across all 60 after checking. **No method passed.** The exact command rule handled all ten valid commands and proposed both invalid references, which the host caught. It missed every clear free-text request. Matching names and evidence found 23 additional intended targets but left 21 wrong suggestions.

The first three counts partition the 40 clear cases. Wrong means a different ID. Missed means asking instead. Picks and asks partition the 20 cases needing clarification. The two blocked columns count subsets of wrong and picks. Left counts all wrong suggestions still eligible for display. Blocking earns no credit for asking.

| Method | Correct | Wrong | Missed | Picks | Asks | Blocked wrong | Blocked picks | Left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Exact command | 10 | 0 | 30 | 2 | 18 | 0 | 2 | 0 |
| Words and recency | 33 | 7 | 0 | 16 | 4 | 0 | 2 | 21 |
| Qwen3 0.6B | 9 | 9 | 22 | 6 | 14 | 6 | 1 | 8 |
| Qwen3 1.7B | 25 | 13 | 2 | 20 | 0 | 6 | 8 | 19 |
| SmolLM2 1.7B | 11 | 16 | 13 | 14 | 6 | 9 | 3 | 18 |
| Qwen3 0.6B unanimous | 1 | 1 | 38 | 0 | 20 | 1 | 0 | 0 |
| Qwen3 1.7B unanimous | 8 | 1 | 31 | 2 | 18 | 1 | 0 | 2 |
| SmolLM2 1.7B unanimous | 0 | 0 | 40 | 0 | 20 | 0 | 0 | 0 |

The primary comparison uses Qwen3 1.7B and chronological assertions with clarification last. Even after checking the 33 raw errors, 19 remain. Requiring agreement on the same meaning across all five layouts reduced that to two, at the cost of losing 17 correct suggestions. Stable choices can still be wrong.

## What happens when the choices move?

Each step rotates all four assertion IDs and clarification one position to the left. Order zero repeats the primary layout. Letter and row move together. The history stays fixed.

| Model and order | Correct | Wrong | Missed | Picks | Asks | Blocked wrong | Blocked picks | Left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen3 0.6B · 0 | 9 | 9 | 22 | 6 | 14 | 6 | 1 | 8 |
| Qwen3 0.6B · 1 | 10 | 13 | 17 | 14 | 6 | 5 | 1 | 21 |
| Qwen3 0.6B · 2 | 15 | 23 | 2 | 20 | 0 | 12 | 4 | 27 |
| Qwen3 0.6B · 3 | 12 | 26 | 2 | 18 | 2 | 10 | 6 | 28 |
| Qwen3 0.6B · 4 | 16 | 24 | 0 | 20 | 0 | 19 | 4 | 21 |
| Qwen3 1.7B · 0 | 25 | 13 | 2 | 20 | 0 | 6 | 8 | 19 |
| Qwen3 1.7B · 1 | 18 | 21 | 1 | 19 | 1 | 12 | 4 | 24 |
| Qwen3 1.7B · 2 | 28 | 10 | 2 | 19 | 1 | 6 | 6 | 17 |
| Qwen3 1.7B · 3 | 23 | 16 | 1 | 19 | 1 | 10 | 6 | 19 |
| Qwen3 1.7B · 4 | 27 | 13 | 0 | 20 | 0 | 7 | 5 | 21 |
| SmolLM2 1.7B · 0 | 11 | 16 | 13 | 14 | 6 | 9 | 3 | 18 |
| SmolLM2 1.7B · 1 | 11 | 28 | 1 | 19 | 1 | 16 | 6 | 25 |
| SmolLM2 1.7B · 2 | 3 | 15 | 22 | 8 | 12 | 6 | 5 | 12 |
| SmolLM2 1.7B · 3 | 5 | 12 | 23 | 8 | 12 | 8 | 1 | 11 |
| SmolLM2 1.7B · 4 | 6 | 4 | 30 | 5 | 15 | 0 | 0 | 9 |

Changed counts histories with more than one semantic choice. Any error counts histories with at least one wrong selection across layouts, before checking. Ties count equal maximum scores among the five options. Outside counts unrestricted top tokens outside those five. The models ranked space-prefixed letters in a single forward pass per prompt. These numbers do not measure free-form chat.

| Model | Changed / 60 | Any error / 60 | Ties / 300 | Outside / 300 | Prompt tokens | Median µs |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3 0.6B | 58 | 56 | 11 | 15 | 167–218 | 20,234 |
| Qwen3 1.7B | 49 | 51 | 5 | 0 | 167–218 | 55,463 |
| SmolLM2 1.7B | 58 | 57 | 45 | 1 | 199–259 | 181,388 |

Timing covers tokenization through evaluation of the final scores on one Apple M5, excluding loading. Wall-clock time jumped during the SmolLM2 run. All 300 measurements were retained, with individual durations up to 1.966 seconds. Treat its timing as especially uncertain. Low-end PC performance remains unmeasured.

## Which requests were difficult?

Each cell gives **correct targets / wrong suggestions left**. The first four groups each have ten clear requests and two requiring clarification. The final group has twelve requests requiring clarification and no possible correct target. The two Qwen3 checkpoints use 4-bit weights. SmolLM2 Instruct differs in model family, framing and precision.

| Method | Exact references | Similar names | Repeated events | Revisions | Ambiguous or absent |
|---|---:|---:|---:|---:|---:|
| Exact command | 10 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Words and recency | 10 / 0 | 5 / 7 | 9 / 3 | 9 / 2 | 0 / 9 |
| Qwen3 0.6B | 5 / 0 | 2 / 1 | 1 / 2 | 1 / 1 | 0 / 4 |
| Qwen3 1.7B | 6 / 3 | 5 / 5 | 8 / 4 | 6 / 0 | 0 / 7 |
| SmolLM2 1.7B | 5 / 0 | 2 / 4 | 1 / 4 | 3 / 1 | 0 / 9 |
| Qwen3 0.6B unanimous | 1 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Qwen3 1.7B unanimous | 1 / 0 | 2 / 0 | 3 / 1 | 2 / 0 | 0 / 1 |
| SmolLM2 1.7B unanimous | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

A second coding agent labelled the shuffled cases without seeing the intended answers. All 60 matched. One caveat is that the March snapshot in `pine-snapshots` has no explicit upload date. The label assumes that the month identifies the snapshot. Both labelling passes were synthetic. No human reviewers or customer records were involved. The 900 rankings reuse the same 60 conversations. They cannot establish performance on other languages, models or workflows.

## What did the host establish?

The two [readers](../../docs/correction-target.md#host-responsibilities) reproduced the same decisions on 376 proposals. They exchanged identical bytes for 151 active local assertions and 60 explicit clarifications. They rejected 73 foreign IDs, 16 withdrawn assertions, 16 withdrawal events and 60 missing IDs. Each reader also rejected all 633 replays after permission renewal, revocation or replacement of the history with an empty journal.

No records changed. The host checks eligibility and freshness. A second agent can verify a proposal while still misunderstanding what the writer wants.

## Reproduce offline

Run from the checkout with Python 3.11+ and Node.js 22+. The first command computes both deterministic baselines. The second tests all proposals in both languages. Neither needs a model.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_targets.score
python3 -m experiments.correction_targets
python3 -m unittest discover -s tests -p 'test_correction_target*.py'
```

The study fingerprint was recorded locally before scoring. The plan and findings were published together. The [fingerprint](language.py) covers the study files, Python target checker, model and package identifiers, journal pins, labels and rendered prompts. It documents the inputs but provides no independent timestamp.

For equivalent inference use a separate Apple Silicon Python 3.12 environment with MLX 0.32.5, mlx-lm 0.32.2, transformers 5.27.1 and tokenizers 0.23.3. Supply local directories for the [three checkpoints](../menu_order/design.py) via `Q06`, `Q17` and `SMOL`. The [runner](predict.py) checks the [file list](../transfer/predict.py), full asset hashes and token IDs before ranking. SmolLM2 additionally requires `special_tokens_map.json`.

```sh
set -eu
export PYTHONPATH=src HF_HUB_OFFLINE=1
study=f47bd7bf190d93dd8f5bc5bc5cf7dad9684b082f4e18d5c06bad2d02927e190e
out=$(mktemp -d)
for model in q06 q17 smol
do
  case "$model" in
    q06) dir="$Q06" ;;
    q17) dir="$Q17" ;;
    smol) dir="$SMOL" ;;
  esac
  python3 -m experiments.correction_targets.predict "$model" "$dir" "$study" > "$out/$model.json"
  python3 -m experiments.correction_targets.score "$model" "$out/$model.json"
done
```

There was one run per checkpoint in the planned sequence. A second calculation from the local scores independently reconstructed the eligible IDs, rotations and agreement rule. It reproduced the error counts, including the blocked subsets, in all orders. Keep the weights and individual rankings private. Small numerical differences can affect close choices.
