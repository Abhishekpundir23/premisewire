# What does it cost to review one history many times?

On a 256-observation feed, verifying once for 16 eligible notes took 53 ms on this machine. Repeating the single-note API took 845 ms. The answers matched. For a single note the two methods took about the same time.

## Reproduce the checks

From the repository root with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m experiments.review_batch --details > review-batch.json
PYTHONPATH=src python3 -m experiments.review_batch --measure --smoke --trials 1 > review-cost.json
```

The first report includes each original note and decision. Its SHA-256 including the final line feed is `4248d6fc2a18a3a5268e9d5b789aa2a8bb83d1092055bd44f4b9140d39873b4a`. The second measures three small queues. For the full grid run `PYTHONPATH=src python3 -m experiments.review_batch --measure > full-cost.json`. Timing and allocation results vary. [Try the six-note desk](../../docs/review-batch.md) for an interactive example.

## Correctness and access

We reused the [routing study's](../routing/RESULTS.md) 16 synthetic histories with four notes each. We checked the ordered results against repeated calls to the current single-note API and a separate calculation from the original jobs. The two APIs share comparison logic, so agreement with the job calculation matters. This is a regression check on known cases. No model made a decision.

All 64 original decisions matched, including IDs, reasons and changed field names. Ten notes could stay. Of 40 requests for follow-up, 32 concerned changed fields, two followed an interruption, three lacked confirmation and three had a mismatched confirmation. Seven comparisons were denied and seven had to wait for an observation.

We checked all 384 queue orders. Altering one record's access or confirmation 83 times preserved all 249 neighboring decisions. All 16 fully denied queues returned denials with an unreadable feed. Five invalid queues failed as a unit. The failures covered a duplicate ID, an invalid grant, a future opening, a conflicting history and a baseline first observed after the opening. None of these controls increase the original sample count.

## Timing and memory

Python 3.12.13 on one arm64 Mac ran both methods in one process. Each method received identical in-memory canonical feed bytes and prepared host metadata. The comparison measures this version's individual API repeated over the queue against one batch call. Time includes parsing and verifying the feed. It excludes file I/O, feed creation, note preparation and computing the reference answer.

Each cell uses one warm-up and the median of three timed passes with alternating method order. The ratio divides the individual total by the batch total. A separate pass with `tracemalloc` records peak traced Python allocations in KiB. This excludes pre-existing inputs and does not measure process resident memory. Every pass checks its results against job records outside the timed interval.

| Observations | Notes | Individual ms | Batch ms | Ratio | Individual KiB | Batch KiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 1 | 0.84 | 0.83 | 1.01× | 54.9 | 55.0 |
| 4 | 16 | 12.96 | 0.86 | 15.06× | 129.3 | 56.5 |
| 4 | 64 | 51.68 | 0.99 | 52.13× | 265.4 | 62.3 |
| 4 | 16 mixed | 6.58 | 0.85 | 7.71× | 93.5 | 58.0 |
| 64 | 1 | 12.67 | 12.78 | 0.99× | 503.5 | 503.3 |
| 64 | 16 | 203.42 | 12.84 | 15.85× | 713.5 | 505.3 |
| 64 | 64 | 822.45 | 13.22 | 62.20× | 803.2 | 511.3 |
| 64 | 16 mixed | 104.16 | 13.04 | 7.99× | 675.8 | 506.6 |
| 256 | 1 | 52.51 | 52.26 | 1.00× | 1940.8 | 1958.9 |
| 256 | 16 | 844.90 | 53.12 | 15.91× | 2240.7 | 1942.8 |
| 256 | 64 | 3399.13 | 54.92 | 61.89× | 2258.4 | 1966.7 |
| 256 | 16 mixed | 425.43 | 53.64 | 7.93× | 2223.9 | 1962.2 |

Each synthetic attempt passes four required jobs with fresh IDs. Selections rotate through both fields, status and receipt. Notes alternate between their opening receipt and the first receipt. Opening revisions cycle in steps of seven, wrapping before the target. This reuses some prefixes, including just nine distinct openings for 64 notes on 64 observations. Mixed queues contain four denied, four unconfirmed and eight eligible notes. Only the eligible ones need evidence.

Repeated decoding and validation dominate the longer queues. A batch shares those checks, while still checking the selected fields of each eligible note separately. It may use slightly more memory on small queues. Three repetitions on one computer cannot establish a latency guarantee. Neither a live service nor a human reviewer participated. The results say nothing about willingness to pay or time saved by a release team.
