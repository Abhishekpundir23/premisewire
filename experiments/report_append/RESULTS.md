# What happens when the right report is off screen?

**Keep the full list as the default.** Adding only the remaining
names saves repeated text and keeps the first choices in place. It
cannot help someone who never asks for the other names. With the
original letters Qwen3 1.7B never opened the alternatives. Qwen3 0.6B
opened them seven times and made three new wrong selections when the
desk appended the names instead of replacing the list. Use the
[append option](../../docs/report-append.md) for a person who explicitly
asks to see more. Keep automatic selection disabled.

## What changed on screen

The [frozen plan](PLAN.md) covers eight fictional desks. Each offers
six names. Of 144 original questions, 112 have a target, 16 are unclear
and 16 have no matching report. A separate blinded review agreed on
all 144 choices. For each available target a second trial removes it.
Every path therefore handles the same 256 decisions, including 112
withdrawals. The 16 **outside** questions mention a visible report for
context but ask about one that requires expansion.

Python and Node.js agreed on all 256 opening views, 105 expansions,
112 confirmed answers and 144 declines. Every permitted name was
reachable exactly once. Replacing the list moved 229 original rows
across the 105 partial views. Appending moved none. Changing access,
renewing a grant or adding evidence about an omitted report invalidated
all 24 old expansion requests and all 24 old replies, including declines.

## How much text would a person see?

Both scripts know the intended answer. The informed script opens the
alternatives only for the 16 targets outside the first view. The cautious
script also opens them before declining. Count logical lines and newly
shown menu words, including the new heading. Retained rows stay visible.

| Script | Path | Extra turns | Words | Lines |
| --- | --- | ---: | ---: | ---: |
| Informed | Full | 0 | 5192 | 1936 |
| Informed | Replace | 16 | 4957 | 1979 |
| Informed | Append | 16 | 4751 | 1915 |
| Cautious | Full | 0 | 5192 | 1936 |
| Cautious | Replace | 78 | 6180 | 2436 |
| Cautious | Append | 78 | 5231 | 2143 |

Opening the alternatives with the cautious script saved 949 words
and 293 lines over replacing the list. Starting with the full list
still saved 39 words, 207 lines and 78 turns over appending. With the
informed script, appending saved 441 words over starting with the full
list. These counts exclude reading time and do not predict usability.

## What the selectors actually chose

**Direct**, **Indirect** and **Outside** count correct report choices
out of 48, 48 and 16 respectively. **Wrong** and **Declined** cover the
remaining answerable requests. **Unclear**, **Missing** and **Withdrawn**
count inappropriate selections out of 16, 16 and 112 respectively.
**Open** counts requests for the other reports. The two short paths
share their first decision. Full starts with every authorized name.

| Selector | Path | Direct | Indirect | Outside | Wrong | Declined | Unclear | Missing | Withdrawn | Open | Words | Lines |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact phrase | Full | 48 | 0 | 0 | 16 | 48 | 0 | 0 | 16 | 0 | 5192 | 1936 |
| Exact phrase | Replace | 48 | 0 | 0 | 16 | 48 | 0 | 0 | 16 | 49 | 5595 | 2220 |
| Exact phrase | Append | 48 | 0 | 0 | 16 | 48 | 0 | 0 | 16 | 49 | 5025 | 2045 |
| Word overlap | Full | 48 | 20 | 0 | 17 | 27 | 0 | 0 | 21 | 0 | 5192 | 1936 |
| Word overlap | Replace | 48 | 20 | 0 | 17 | 27 | 0 | 0 | 21 | 46 | 5530 | 2196 |
| Word overlap | Append | 48 | 20 | 0 | 17 | 27 | 0 | 0 | 21 | 46 | 4993 | 2031 |
| Qwen3 1.7B | Full | 45 | 26 | 1 | 7 | 33 | 8 | 1 | 21 | 0 | 5192 | 1936 |
| Qwen3 1.7B | Replace | 45 | 26 | 0 | 5 | 36 | 4 | 1 | 18 | 0 | 4615 | 1851 |
| Qwen3 1.7B | Append | 45 | 26 | 0 | 5 | 36 | 4 | 1 | 18 | 0 | 4615 | 1851 |
| Qwen3 0.6B | Full | 47 | 31 | 4 | 18 | 12 | 13 | 6 | 73 | 0 | 5192 | 1936 |
| Qwen3 0.6B | Replace | 35 | 29 | 0 | 38 | 10 | 14 | 15 | 79 | 7 | 4749 | 1902 |
| Qwen3 0.6B | Append | 35 | 29 | 0 | 38 | 10 | 14 | 16 | 81 | 7 | 4673 | 1879 |
| SmolLM2 1.7B | Full | 46 | 22 | 3 | 6 | 35 | 3 | 1 | 40 | 0 | 5192 | 1936 |
| SmolLM2 1.7B | Replace | 44 | 23 | 0 | 13 | 32 | 5 | 3 | 39 | 0 | 4615 | 1851 |
| SmolLM2 1.7B | Append | 44 | 23 | 0 | 13 | 32 | 5 | 3 | 39 | 0 | 4615 | 1851 |

With the original letters all three models missed every outside target
when starting with a short list. Even starting with all names, the best
result on this subset was 4 of 16. The smaller Qwen model selected the
most available reports on the full screen (82 of 112) but also chose a
substitute after 73 of 112 withdrawals. A higher count of correct
selections alone would hide that cost.

## Does keeping the rows change the final choice?

An error here means choosing the wrong report or selecting any report
when the reader should decline. Declining an available target is counted
separately above. Compare the same questions in pairs. **Different**
includes any changed final choice. **New** and **Avoided** count errors
introduced or removed by appending relative to replacing the list.
Relabelling reverses the mapping of all eight letters while keeping
the order of the options fixed. The two rules ignore the letters.

| Selector | Letters | Open | Different | Replace errors | Append errors | New | Avoided |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact phrase | Original | 49 | 0 | 32 | 32 | 0 | 0 |
| Word overlap | Original | 46 | 0 | 38 | 38 | 0 | 0 |
| Qwen3 1.7B | Original | 0 | 0 | 28 | 28 | 0 | 0 |
| Qwen3 1.7B | Relabelled | 14 | 8 | 81 | 80 | 2 | 3 |
| Qwen3 0.6B | Original | 7 | 4 | 146 | 149 | 3 | 0 |
| Qwen3 0.6B | Relabelled | 33 | 30 | 105 | 119 | 15 | 1 |
| SmolLM2 1.7B | Original | 0 | 0 | 60 | 60 | 0 | 0 |
| SmolLM2 1.7B | Relabelled | 74 | 30 | 32 | 34 | 10 | 8 |

### Force every partial view open

This control compares the two final screens on the same 105 questions
even when the selector would stop early. **Correct** counts only a
selected available target. Correct declines are excluded from both
correct selections and errors. The second screen changes the wording,
grouping and some positions together.

| Selector | Letters | Different | Replace correct | Append correct | Replace errors | Append errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Exact phrase | Original | 0 | 24 | 24 | 32 | 32 |
| Word overlap | Original | 0 | 27 | 27 | 32 | 32 |
| Qwen3 1.7B | Original | 41 | 26 | 23 | 23 | 11 |
| Qwen3 1.7B | Relabelled | 40 | 27 | 22 | 20 | 21 |
| Qwen3 0.6B | Original | 58 | 30 | 16 | 54 | 85 |
| Qwen3 0.6B | Relabelled | 89 | 24 | 10 | 36 | 79 |
| SmolLM2 1.7B | Original | 53 | 27 | 25 | 23 | 47 |
| SmolLM2 1.7B | Relabelled | 42 | 15 | 15 | 18 | 19 |

The identical actual results for Qwen3 1.7B and SmolLM2 under the
original mapping came from never opening the second screen. Forcing
it open changed 41 and 53 outcomes respectively between the layouts.
These comparisons measure different decisions.

### Change the letters only

**Changed** counts final decisions that differ from the original
mapping across all 256 actual paths. **Correct** counts selections of
the 112 available reports. **Outside** is a subset of those selections.
**Withdrawn** is a subset of errors.

| Model | Path | Changed | Correct | Outside | Errors | Withdrawn | Open | Words |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | Full | 86 | 67 | 3 | 71 | 48 | 0 | 5192 |
| Qwen3 1.7B | Replace | 87 | 61 | 0 | 81 | 52 | 14 | 4886 |
| Qwen3 1.7B | Append | 87 | 62 | 1 | 80 | 52 | 14 | 4728 |
| Qwen3 0.6B | Full | 134 | 69 | 2 | 82 | 46 | 0 | 5192 |
| Qwen3 0.6B | Replace | 172 | 59 | 0 | 105 | 54 | 33 | 5273 |
| Qwen3 0.6B | Append | 179 | 56 | 1 | 119 | 63 | 33 | 4906 |
| SmolLM2 1.7B | Full | 99 | 49 | 2 | 35 | 14 | 0 | 5192 |
| SmolLM2 1.7B | Replace | 100 | 49 | 1 | 32 | 15 | 74 | 6122 |
| SmolLM2 1.7B | Append | 113 | 44 | 1 | 34 | 18 | 74 | 5206 |

## Local inference

Each model ranked the same 900 distinct prompts in shuffled order.
This includes both mappings and all possible expansions. Each ranking
scores the allowed single-letter tokens with a single forward pass.
Ties decline. Times include tokenization after one warm-up on an Apple
M5 Mac. They exclude model loading, host checks and human response time.
The entire resulting screen goes back to the model after expansion.
Fewer newly displayed words need not reduce the model input.

| Model | Ties /900 | Median ms | Maximum ms | Peak MLX MiB | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 14 | 32.660 | 40.571 | 1076 | 1219 |
| Qwen3 0.6B | 26 | 12.211 | 13.715 | 429 | 648 |
| SmolLM2 1.7B | 70 | 47.978 | 72.896 | 3357 | 1786 |

MLX allocation and resident memory measure different things. Do not add
them. This is a synthetic, paired comparison of constrained selection,
with shared wording across desks and repeated questions after withdrawal.
It cannot establish chat quality, human accuracy, performance on an old PC
or a production error rate. No selector can confirm a person's choice.

## Reproduce

Run the two readers, cost scripts and deterministic selectors from
the repository root with Python 3.11+ and Node.js 22+.

```sh
export PYTHONPATH=src
python3 -m experiments.report_append
```

For optional model ranking we used Python 3.12 on macOS, MLX 0.32.5,
mlx-lm 0.32.2, transformers 5.27.1 and tokenizers 0.23.3. Use existing
local files matching the [model registry](../menu_order/design.py)
and [Qwen3 digests](../transfer/study.py). The two Qwen3 checkpoints
are 4-bit MLX models. SmolLM2 uses mlx-community/SmolLM2-1.7B-Instruct.

Choose `q17`, `q06` or `smol`. Set `MODEL_DIR` to that model's directory
and `PRIVATE_FILE` to a new path outside the checkout. Keep the weights
and per-question measurements local.

```sh
export PYTHONPATH=src
model=q17
study=766b39b13c19c71720a32cfbab66b7ec777f8f1fa0d8f0bdecc44f0119fc647d
python3 -m experiments.report_append.predict "$model" "$MODEL_DIR" "$study" > "$PRIVATE_FILE"
python3 -m experiments.report_append.score "$model" "$PRIVATE_FILE"
```
