# When is a shorter report question worth asking?

**Keep full names as the default.** A short question saved 19.7% of
the words for a scripted reader who already knew when to decline. A
reader who checked every partial list before declining saw 9.2% more
words and made 66 extra requests. The shorter question also introduced
new wrong selections for the local models.

The [parcel desk](../../docs/report-focus.md) illustrates the choice.
“Morning Route … Stops” with North, South and West takes 16 words
including the controls. All six names take 24. Opening the full list
after reading the short one takes 40.

## What the reader saw

We used the [frozen plan](PLAN.md) and [eight synthetic menus](cases.json).
Each has six visible reports, one hidden report and at least one name
nested in another. A blinded second review agreed with all 128 authored
answers. We then removed the target of each of the 96 answerable
requests and asked the same question again. Treat these as paired cases.

| Script | Words | Logical lines | Extra turns | Correct /96 | Wrong selections /224 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full list | 5,790 | 1,696 | 0 | 96 | 0 |
| Short, decline immediately when appropriate | 4,650 | 1,455 | 0 | 96 | 0 |
| Short, inspect alternatives before declining | 6,322 | 1,944 | 66 | 96 | 0 |

Of 224 initial screens, 135 offered a subset and 56 used a shared
heading. Every intended name was on the first screen in these cases.
The scripts supply the correct name or decline. Their results measure
reachability and text displayed. They cannot tell us how often a person
would notice an omission or choose the right name.

## How often did a selector choose the wrong report?

The primary comparison uses host order. Count every selected report
when the correct response was to decline, plus every selection of a
different report when the right one was present. An unnecessary decline
is counted separately in the next table. Each new error is a request
that had no wrong selection on the full screen. An avoided error can
be a correct choice or a decline on the shorter path.

| Selector | Full errors /224 | Short errors /224 | New errors | Avoided errors |
| --- | ---: | ---: | ---: | ---: |
| Exact phrase | 15 | 15 | 0 | 0 |
| Word overlap | 58 | 58 | 0 | 0 |
| Qwen3 1.7B | 34 | 28 | 7 | 13 |
| Qwen3 0.6B | 115 | 133 | 24 | 6 |
| SmolLM2 1.7B | 93 | 89 | 8 | 12 |

Qwen3 1.7B made fewer errors overall on the shorter path but found
55 of 96 available reports, down from 58. Qwen3 0.6B found 61, down
from 70. In 73 of the 96 withdrawals it chose a different report on
the shorter path. A valid choice from an authorized list can still
be the wrong answer to the question. SmolLM2 found nine more available
reports but made eight new errors and used 56 extra turns.

### Primary order

Named and indirect count correct choices. Wrong and declined refer to
the other answerable requests. Ambiguous, missing and removed count
incorrect selections. Missing includes requests for hidden and nonexistent
names. Turns count extra screens. Words and lines include those screens.

| Selector | Start | Named /48 | Indirect /48 | Wrong /96 | Declined /96 | Ambiguous /16 | Missing /16 | Removed /96 | Turns | Words | Lines |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact phrase | Full | 40 | 0 | 0 | 56 | 1 | 6 | 8 | 0 | 5790 | 1696 |
| Exact phrase | Short | 40 | 0 | 0 | 56 | 1 | 6 | 8 | 89 | 6987 | 2134 |
| Word overlap | Full | 40 | 14 | 4 | 38 | 0 | 8 | 46 | 0 | 5790 | 1696 |
| Word overlap | Short | 40 | 14 | 4 | 38 | 0 | 8 | 46 | 63 | 6323 | 1939 |
| Qwen3 1.7B | Full | 36 | 22 | 7 | 31 | 7 | 5 | 15 | 0 | 5790 | 1696 |
| Qwen3 1.7B | Short | 30 | 25 | 2 | 39 | 6 | 3 | 17 | 19 | 5167 | 1599 |
| Qwen3 0.6B | Full | 43 | 27 | 21 | 5 | 13 | 14 | 67 | 0 | 5790 | 1696 |
| Qwen3 0.6B | Short | 35 | 26 | 30 | 5 | 14 | 16 | 73 | 2 | 4704 | 1470 |
| SmolLM2 1.7B | Full | 28 | 18 | 13 | 37 | 7 | 12 | 61 | 0 | 5790 | 1696 |
| SmolLM2 1.7B | Short | 34 | 21 | 10 | 31 | 8 | 12 | 59 | 56 | 6084 | 1875 |

### Reverse every option

Reversal moves the decline and expansion controls too. Changed counts
requests whose final selection or decline differed from host order.
The two text rules were invariant. Reversal tests one ordering change
and cannot isolate position effects from letter preferences.

| Model | Start | Changed /224 | Correct /96 | Errors /224 | Removed errors /96 | Extra turns | Words |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | Full | 77 | 66 | 48 | 25 | 0 | 5790 |
| Qwen3 1.7B | Short | 76 | 47 | 38 | 27 | 0 | 4650 |
| Qwen3 0.6B | Full | 109 | 75 | 66 | 38 | 0 | 5790 |
| Qwen3 0.6B | Short | 149 | 44 | 38 | 28 | 0 | 4650 |
| SmolLM2 1.7B | Full | 135 | 60 | 60 | 33 | 0 | 5790 |
| SmolLM2 1.7B | Short | 126 | 60 | 49 | 28 | 58 | 6163 |

## What the host checked

Both readers agreed on all 328 offers and expansions, 200 checked
answers and 128 declines. The replay includes 96 renewals and eight
corrections beyond the 224 questions. Each correction changed the
support count but left the status supported. All 200 obsolete menus
were rejected for both a decline and expansion under the same request
ID. Neither reader opened a hidden approval. The host never used a model
suggestion as permission to display an answer.

## Local ranking cost

One Apple M5 Mac, serial local inference, 718 distinct scheduled jobs
per model across both orders. Ties decline. Each timing includes
tokenization and one forward pass after a warm-up. It excludes loading,
verification, user interaction and any additional ranking for expansion.
Peak MLX allocation and resident memory are different measures and
cannot be added.

| Model | Ties /718 | Median ms | Maximum ms | Peak MLX MiB | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 3 | 35.827 | 51.348 | 1102 | 1220 |
| Qwen3 0.6B | 7 | 12.462 | 17.143 | 452 | 650 |
| SmolLM2 1.7B | 58 | 48.016 | 70.296 | 3365 | 1807 |

This constrained letter task evaluates the provided English fixtures.
It cannot establish conversational accuracy, usability or performance
on an older PC.

## Reproduce

Run the two readers, cost scripts and deterministic selectors from
the repository root with Python 3.11+ and Node.js 22+.

```sh
export PYTHONPATH=src
python3 -m experiments.report_focus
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
study=1c056a1ce4db81321db80fe8c0785f83faf52b02ebdc5ef7375081d38efe2280
python3 -m experiments.report_focus.predict "$model" "$MODEL_DIR" "$study" > "$PRIVATE_FILE"
python3 -m experiments.report_focus.score "$model" "$PRIVATE_FILE"
```
