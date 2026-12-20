# Which method should evaluate a delivery?

**Always using batch took the least total time on these 18 synthetic deliveries.** Summing one median per delivery on a single Mac gave 13.143 ms for batch, 13.630 ms for automatic selection and 21.832 ms for incremental evaluation. Automatic selection saved 37.6% relative to always using incremental evaluation and took 3.7% longer than always using batch.

The [frozen choice](PLAN.md) picked the faster fixed method in 11 of 18 cases. Its largest miss was a narrow policy receiving many changes. A different kind of miss came from replacing the same proof repeatedly. Many rules depended on the replaced evidence. None of their premises changed status. A reviewer handling frequent evidence replacements should measure the incremental method on its own workload.

These are Python results. See the separate [Node.js measurements](PEERS.md).

## Correctness

The [runner](./__init__.py) checked **91 watched questions across 831 publications** with 1,215 new events. There were 3,660 individual question and publication combinations, including 2,015 verdict changes and 512 changes in evidence alone. In 59 question histories a verdict returned to an earlier state. The 96 gaps left 25 individual findings unresolved.

- All three methods produced the same reports and closing receipts in both the inline and cached formats. The 18 cases gave 108 deliveries across formats and methods. The counts above include each case just once.
- The [reference](reference.py) used full visibility for each watched question and fresh receipts for the endpoint facts. A separate route calculation checked each published decision and derived the planned and logical rule counts directly from the active input signs.
- Each of the 108 results received a subsequent two-save safety correction through incremental evaluation. Every continuation matched full replay. Rereading a retained view after the correction still returned its old receipts. The continuations are outside the totals above and the timers.

## What the reviewer knew before evaluation

The [fixtures](routes.py) model a dispatch service. A route needs a common permit, its local clearance and explicit confirmation that conditions are safe. A blocker supplies independent negative support. Some policies pass the gate result through additional rules before the final decision. A separate backorder rule depends on an extra lane and falls outside every watch.

In the table, **N** counts new publications including gaps. **R** counts all relevant rules. **P** counts how many rule checks the incoming messages could trigger across those publications, counting rules of either sign and including inactive paths and replacements. The selector uses batch when N ≥ 8, P ≥ 8 × N and P ≥ 4 × R. It chose batch on 12 deliveries. The last column gives the logical incremental checks reported by all three methods. These counts are independent of how many machine operations an engine uses.

| Delivery | Questions | N | R | P | Logical checks |
| --- | ---: | ---: | ---: | ---: | ---: |
| one | 4 | 1 | 8 | 8 | 8 |
| seven | 4 | 7 | 8 | 56 | 56 |
| eight | 4 | 8 | 8 | 64 | 64 |
| narrow | 1 | 96 | 7 | 672 | 672 |
| local15 | 4 | 15 | 32 | 120 | 120 |
| local16 | 4 | 16 | 32 | 128 | 128 |
| selective | 8 | 64 | 32 | 256 | 256 |
| shared | 8 | 32 | 64 | 2,048 | 2,048 |
| inactive | 8 | 32 | 64 | 2,048 | 256 |
| replacement | 8 | 32 | 64 | 2,048 | 0 |
| opposed | 8 | 32 | 64 | 512 | 512 |
| disputed | 8 | 32 | 64 | 2,048 | 2,048 |
| combined | 4 | 16 | 32 | 128 | 0 |
| gaps | 4 | 16 | 32 | 128 | 0 |
| unwatched | 4 | 64 | 32 | 0 | 0 |
| mixed | 6 | 64 | 60 | 2,400 | 2,400 |
| deep | 1 | 48 | 96 | 4,608 | 4,608 |
| long | 3 | 256 | 48 | 8,448 | 8,448 |

The first four rows alternate withdrawal and restoration of the common permit. The next three toggle one lane at a time, moving to the next lane after each pair. The 15- and 16-publication deliveries straddle the threshold at four times the rule count. The extra publication restores the last lane’s clearance.

Three deliveries illustrate how the same estimate of 2,048 possible checks can lead to different costs.

- **Shared** withdrew and restored the permit in successive saves. The incremental method checked all 2,048.
- **Inactive** used the same changes with the safety confirmation missing. The permit changed. The gate stayed closed, so the incremental method checked one rule per route in each save, totaling 256 checks.
- **Replacement** withdrew and reissued the permit in a single save each time. Its ID changed with the decision still supported. All 256 question updates changed evidence alone. The incremental method checked zero rules.

**Opposed** alternated a blocker while the positive route remained supported. **Disputed** and **deep** used a second writer to dispute the common permit, blocking downstream support. **Combined** reported and withdrew a blocker together. **Gaps** used the same events with the internal boundaries unknown. All four findings on each of four questions remained unknown in that case. **Unwatched** changed only the extra lane. **Mixed** and **long** paired a local change with permit, extra lane, disputed permit or blocker changes, marking blocker groups as gaps.

## Timing results

Median microseconds per delivery, rounded after aggregation. **Choice** names the fixed method selected by the plan. **Loss** measures how much longer that fixed method took than the faster fixed method on this case. The loss calculation excludes automatic selection overhead.

| Delivery | Choice | Incremental | Batch | Automatic | Loss |
| --- | --- | ---: | ---: | ---: | ---: |
| one | incremental | 26.0 | 29.9 | 26.4 | 0.0 |
| seven | incremental | 120.2 | 104.5 | 120.3 | 15.7 |
| eight | batch | 138.5 | 118.8 | 121.2 | 0.0 |
| narrow | incremental | 1,323.3 | 1,076.8 | 1,326.8 | 246.5 |
| local15 | incremental | 234.8 | 206.0 | 237.5 | 28.8 |
| local16 | batch | 252.3 | 217.6 | 222.0 | 0.0 |
| selective | incremental | 840.8 | 763.3 | 854.6 | 77.5 |
| shared | batch | 1,315.2 | 486.9 | 489.5 | 0.0 |
| inactive | batch | 501.7 | 467.4 | 461.3 | 0.0 |
| replacement | batch | 593.7 | 668.3 | 678.8 | 74.6 |
| opposed | batch | 610.7 | 508.5 | 511.2 | 0.0 |
| disputed | batch | 1,358.9 | 511.5 | 514.6 | 0.0 |
| combined | batch | 290.1 | 310.9 | 318.9 | 20.8 |
| gaps | batch | 288.2 | 309.4 | 313.0 | 21.2 |
| unwatched | incremental | 615.0 | 643.0 | 620.2 | 0.0 |
| mixed | batch | 2,252.1 | 1,268.7 | 1,291.0 | 0.0 |
| deep | batch | 2,602.3 | 646.8 | 652.5 | 0.0 |
| long | batch | 8,468.7 | 4,804.2 | 4,869.8 | 0.0 |

Batch won 13 fixed-method comparisons and incremental won five. The selector missed four batch wins and three incremental wins. The `narrow` case alone accounted for 246.5 µs of loss. Its seven affected rules per save fell below the required average of eight despite 96 consecutive changes.

| Sum over the 18 deliveries | Milliseconds |
| --- | ---: |
| Lower fixed median on each case, with hindsight | 12.994 |
| Invoke the selected fixed method directly | 13.479 |
| Observed automatic evaluation | 13.630 |

The seven choices cost 0.485 ms in aggregate. Automatic execution added another 0.151 ms, or 1.1%, against calling the selected methods directly. This is a difference of measured medians and includes timing noise. A small negative difference is also possible on individual cases.

The [timing script](timing.py) first verifies all workloads. For each it prepares the same opening watch and inline journal frame. Each timed call verifies the update, evaluates it and reads the closing receipt for every goal. The automatic call includes its own selection. The separate inspection of the plan, fixture preparation, opening construction, follow-up correction and result comparisons are outside the timer. The script checks every timed result. It discards a warm-up for each method and rotates through three starting positions across 27 measurements per method per case.

The measurements used Python 3.12.13 on one Apple silicon Mac. They exclude disk, network, model calls and long-running service effects. This workload mix was designed to test the thresholds. A busy route contributes more time than a short delivery, and these totals do not estimate customer traffic. The previous [120-layer reversal example](../watch/RESULTS.md) helped motivate this test and is excluded from these results. The selector was unchanged throughout. Any revised thresholds need fresh schedules.

## Reproduce locally

Run from the source checkout with Python 3.11–3.14. The detailed output includes the plan, counts, frame size and a digest of the expected report and closing receipts for each delivery. The timing file includes all samples in nanoseconds.

```sh
PYTHONPATH=src python3 -m experiments.watch_batch
PYTHONPATH=src python3 -m experiments.watch_batch --details > watch-batch-details.json
PYTHONPATH=src python3 -m experiments.watch_batch.timing > watch-batch-timing.json
PYTHONPATH=src python3 -m unittest discover -s tests -p test_watch_batch_study.py
```

The detailed JSON including its final newline had SHA-256 `b1bb436bc4344963ba0b0a1d295a73b908e5ba071b09f819d66fa11f27e75166` on all four local Python versions. The [tests](../../tests/test_watch_batch_study.py) exercise the thresholds, interpretation of gaps, identical estimates with different work, rejection of changed results and arithmetic of timing losses. They set no speed requirement.
