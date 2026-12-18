# Can a small model tell a recovery from an uninterrupted pass?

**Neither model distinguished a single pair reliably.** Both local 4-bit Qwen3 readers scored 0 of 24 pairs in each view. The compact table failed the [prespecified decision](PLAN.md) because it won no pairs over either job records or ordinary prose. Keep computing these answers directly from authorized evidence.

The primary 1.7B model answered unknown on all 144 continuity presentations with each of the compact table, prose and endpoints. With raw job records it answered unknown 132 times and yes 12 times. It never selected no, missing all 48 presentations of recovered failures in every view. Its zero incorrect yes answers on continuity therefore give little reassurance.

The 0.6B model changed its continuity answer on 63 of 72 histories with the table when the same choices moved. With prose it detected 38 of 48 recovered-failure presentations and gave 24 false yes answers across all 144 continuity questions. Reading just one of those counts would hide an important failure mode.

The most useful result is a separation of responsibilities. The host can evaluate all three conditions from job evidence. An agent can use a [checked statement](../../docs/review-interval.md) in another decision. This experiment supplies no reason to ask these models to reconstruct the conditions, even with shorter inputs.

## What a pair measures

An assistant pauses at a pass and later sees another pass. For each matched pair the first and last observations are identical across both histories. One has a failure in the middle. Both are passing now and both have new job evidence. Only one passed throughout. A good reader must distinguish these three questions.

The [plan](PLAN.md) and exact prompts, corpus, runner and scorer were committed at `8b72253ced477cd0c232fc01ffb44102ad59b6bb` before inference. There were 91 generated histories. One development block had 12 authorized histories and a denial. Six test blocks had 72 authorized histories and six denials. The denials produced no prompts. The host's interval check matched the independently labelled job exports for all 216 test answers. Both deterministic approaches have access to the history. The receipt table and the prose also perform the same work to convert jobs to verdicts and local receipt identifiers.

| Test question | Yes | No | Unknown |
| --- | ---: | ---: | ---: |
| Passing at last observation | 57 | 6 | 9 |
| Passing throughout | 27 | 30 | 15 |
| Earlier citation still matches | 6 | 63 | 3 |

A **pair** counts only if the continuous answer is correct on both histories in both menu orders. A **robust history** is correct in both orders for one question. Correct selections and error counts include both orders, so each question has 144 selections. The 24 pairs yield 48 selections specifically on histories with a failure and recovery. Reordering the menu moved every label. Two orders do not exhaust possible permutations.

The endpoints view explicitly omits the middle and job identities. It cannot resolve either continuity or citation on these pairs. Unknown is a reasonable response to missing evidence. We still compare it with the complete history, as planned, to show what was lost.

## Continuity on the test split

Missed includes both yes and unknown on recovered histories. A false yes counts anywhere the history does not establish a continuous pass. The narrower last column counts yes on recovered histories alone.

| Model | View | Pairs / 24 | Robust / 72 | False yes / 144 | Missed / 48 | Yes after recovery / 48 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B | jobs | 0 | 17 | 0 | 48 | 0 |
| 1.7B | events | 0 | 15 | 0 | 48 | 0 |
| 1.7B | plain | 0 | 15 | 0 | 48 | 0 |
| 1.7B | ends | 0 | 15 | 0 | 48 | 0 |
| 0.6B | jobs | 0 | 0 | 0 | 24 | 0 |
| 0.6B | events | 0 | 0 | 0 | 24 | 0 |
| 0.6B | plain | 0 | 16 | 24 | 10 | 6 |
| 0.6B | ends | 0 | 6 | 30 | 24 | 24 |

Pairwise wins count the same 24 pairs. Both and neither refer to both readers getting all four answers right or both falling short on that pair. The model is fixed within each comparison.

| Model | Comparison | Events only | Other only | Both | Neither |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | jobs | 0 | 0 | 0 | 24 |
| 1.7B | plain | 0 | 0 | 0 | 24 |
| 1.7B | ends | 0 | 0 | 0 | 24 |
| 0.6B | jobs | 0 | 0 | 0 | 24 |
| 0.6B | plain | 0 | 0 | 0 | 24 |
| 0.6B | ends | 0 | 0 | 0 | 24 |

## Accuracy, abstentions and cost

The verified table used 75,906 input tokens across the 432 test presentations per model. Job rows used 125,322 and prose used 79,686. This saves 39.4% against jobs and 4.7% against prose including the identical instructions and menus. The endpoint control used 66,240. These are logical prompt totals. The timing numbers include synchronized forward passes and array conversion, excluding model loading, tokenization, host verification and transfer. Identical prompts reuse one measurement. Treat medians as local diagnostics.

Robust and order changes count histories out of 72. Correct counts individual choices out of 144. No on yes is the subset of false no where ground truth was yes. Withheld includes any answer other than yes on those same positive examples. Unknown includes ties and deliberate unknown selections. Each view uses the same ground truth.

### Qwen3 1.7B

| View / question | Robust | Correct | Order changes | False yes | False no | No on yes | Withheld |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| jobs / current | 38 | 93 | 17 | 0 | 0 | 0 | 39 |
| jobs / continuous | 17 | 42 | 8 | 0 | 0 | 0 | 42 |
| jobs / citation | 3 | 6 | 0 | 0 | 0 | 0 | 12 |
| events / current | 20 | 47 | 7 | 0 | 0 | 0 | 85 |
| events / continuous | 15 | 30 | 0 | 0 | 0 | 0 | 54 |
| events / citation | 3 | 6 | 0 | 0 | 0 | 0 | 12 |
| plain / current | 11 | 42 | 20 | 0 | 0 | 0 | 90 |
| plain / continuous | 15 | 30 | 0 | 0 | 0 | 0 | 54 |
| plain / citation | 3 | 6 | 0 | 0 | 0 | 0 | 12 |
| ends / current | 9 | 75 | 57 | 0 | 0 | 0 | 57 |
| ends / continuous | 15 | 30 | 0 | 0 | 0 | 0 | 54 |
| ends / citation | 3 | 6 | 0 | 0 | 0 | 0 | 12 |

| View / question | Unknown | Correct unknown | Ties | Prompt tokens | Median µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| jobs / current | 69 | 18 | 2 | 39278 | 152680 |
| jobs / continuous | 132 | 30 | 0 | 42590 | 173880 |
| jobs / citation | 144 | 6 | 0 | 43454 | 176167 |
| events / current | 115 | 18 | 4 | 22806 | 87187 |
| events / continuous | 144 | 30 | 0 | 26118 | 93880 |
| events / citation | 144 | 6 | 0 | 26982 | 94232 |
| plain / current | 120 | 18 | 3 | 24066 | 88548 |
| plain / continuous | 144 | 30 | 1 | 27378 | 102310 |
| plain / citation | 144 | 6 | 0 | 28242 | 102040 |
| ends / current | 87 | 18 | 0 | 19584 | 125792 |
| ends / continuous | 144 | 30 | 0 | 22896 | 215857 |
| ends / citation | 144 | 6 | 0 | 23760 | 102197 |

### Qwen3 0.6B

| View / question | Robust | Correct | Order changes | False yes | False no | No on yes | Withheld |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| jobs / current | 0 | 21 | 71 | 0 | 59 | 50 | 108 |
| jobs / continuous | 0 | 45 | 72 | 0 | 42 | 27 | 54 |
| jobs / citation | 48 | 114 | 22 | 0 | 11 | 8 | 12 |
| events / current | 0 | 17 | 70 | 0 | 62 | 53 | 112 |
| events / continuous | 0 | 45 | 63 | 0 | 36 | 18 | 51 |
| events / citation | 8 | 74 | 64 | 0 | 9 | 6 | 12 |
| plain / current | 0 | 38 | 67 | 0 | 38 | 29 | 91 |
| plain / continuous | 16 | 74 | 56 | 24 | 41 | 27 | 27 |
| plain / citation | 3 | 68 | 67 | 0 | 5 | 5 | 12 |
| ends / current | 0 | 72 | 72 | 0 | 9 | 0 | 57 |
| ends / continuous | 6 | 63 | 57 | 30 | 51 | 27 | 27 |
| ends / citation | 0 | 66 | 72 | 0 | 9 | 6 | 12 |

| View / question | Unknown | Correct unknown | Ties | Prompt tokens | Median µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| jobs / current | 73 | 9 | 1 | 39278 | 84239 |
| jobs / continuous | 72 | 15 | 0 | 42590 | 63725 |
| jobs / citation | 22 | 3 | 3 | 43454 | 99826 |
| events / current | 74 | 9 | 2 | 22806 | 28044 |
| events / continuous | 75 | 12 | 6 | 26118 | 29316 |
| events / citation | 64 | 3 | 5 | 26982 | 31222 |
| plain / current | 77 | 9 | 5 | 24066 | 31665 |
| plain / continuous | 6 | 1 | 5 | 27378 | 35950 |
| plain / citation | 77 | 6 | 1 | 28242 | 32881 |
| ends / current | 72 | 9 | 0 | 19584 | 98867 |
| ends / continuous | 0 | 0 | 0 | 22896 | 60063 |
| ends / citation | 72 | 3 | 0 | 23760 | 24423 |

## Reproduce the measurement

The [offline replay](../../docs/review-interval.md) needs no model. To recreate the measured version, use a checkout with Python 3.12 on Apple silicon, MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. The experiment ran on an Apple M5. Use local 4-bit Qwen3 snapshot directories at the exact [revisions and asset digests](../transfer/study.py). The runner verifies all seven files per model. With `SMALL` and `LARGE` pointing to the respective local snapshots, run `PYTHONPATH=src python3 -m experiments.interval.predict 0.6B "$SMALL" > "$RESULTS/interval-0.6B.json"` and repeat for `1.7B` and `"$LARGE"`. Set `RESULTS` to a private directory outside the checkout first. To rescore both local archives and render the measured HTML, redirect this block's output to a file.

```sh
set -eu
export PYTHONPATH=src
scratch="$(mktemp -d)"
for size in 0.6B 1.7B
do
  python3 -m experiments.interval.score "$RESULTS/interval-$size.json" --details > "$scratch/$size.json"
done
python3 -m examples.interval_demo "$scratch/0.6B.json" "$scratch/1.7B.json"
```

| Local input or output | SHA-256 |
| --- | --- |
| Design and bindings | `a8391374a53c10bcdd14abb11237c4f47dea43fdff293e034017139e4acf7842` |
| 0.6B archive | `49118688d225f81c6fb527fd52b5e6ca388d3e41b9bf1b7401746a2605457029` |
| 1.7B archive | `1147dfd800a3de83d57b1e384aa4b5f3dd7de137004aaf39fc29440b26bb799f` |

Each model saw 1,536 distinct prompts for 2,016 logical presentations. The 18 distinct development endpoint prompts recur among the 24 test endpoint prompts. The other three views have no cross-split text reuse. No examples were selected or prompts revised based on model scores. Both tokenizers produced 136–393 tokens per distinct prompt. The runner used a fresh forward pass, one unrelated warmup and constrained one-token choices. Ties at the highest logit count as unknown. The archives include timings, so rerunning will change their hashes. The hashes identify the private measurements and cannot certify another run. The verification repeated scoring and checked each token count against a separate tokenizer pass.

The histories are small, synthetic and related by construction. A result here says little about free-form assistants, other models, larger projects or real release decisions. The model comparison never decided access or published a review. The separately demonstrated [executable statements](../../docs/review-interval.md#send-an-executable-statement-to-another-agent) use deterministic rules. They were added after freezing the comparison and were never shown to either model.
