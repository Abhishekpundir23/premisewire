# Does a second implementation choose the same method?

Python and Node.js chose the same method on all 18 schedules in the [frozen comparison](PLAN.md). Both selected batch on twelve. Node.js 22.18.0 and 26.5.0 reproduced the Python reports, closing receipts and the next two publications after switching methods. The tests include the full evidence and cached wire formats, local recovery and a verified retry. All data is synthetic.

## Cost on the same Apple silicon Mac

Each row sums the 18 per-schedule medians in milliseconds. The lower fixed total uses the cheaper of the two forced medians for each schedule after measurement. A miss counts any slower selection, even a difference below a microsecond. Excess is the sum of the losses from those choices. Overhead compares the automatic total with invoking the chosen methods directly. Clock noise affects both.

| Runtime | Incremental | Batch | Automatic | Lower fixed total | Misses | Excess | Overhead |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Node.js 22 | 6.426 | 4.978 | 5.108 | 4.925 | 7 | 0.088 | 0.095 |
| Node.js 26 | 6.371 | 5.337 | 5.436 | 5.258 | 9 | 0.087 | 0.091 |

Automatic reduced the total relative to incremental in both runs. Always using batch gave the lowest aggregate time on these schedules. For a single publication the incremental method won in both runtimes. The results support retaining both options. They cannot establish which method wins on customer traffic or rank language runtimes.

## Per-schedule medians in microseconds

| Schedule | Selected | 22 incremental | 22 batch | 22 auto | 26 incremental | 26 batch | 26 auto |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| one | incremental | 12.1 | 15.5 | 12.2 | 12.3 | 16.5 | 12.4 |
| seven | incremental | 43.1 | 44.7 | 42.9 | 45.4 | 49.0 | 45.5 |
| eight | batch | 48.2 | 50.4 | 51.4 | 52.0 | 55.0 | 54.9 |
| narrow | incremental | 468.4 | 431.3 | 465.2 | 519.5 | 487.1 | 519.0 |
| local15 | incremental | 86.9 | 85.2 | 87.9 | 88.7 | 92.9 | 90.4 |
| local16 | batch | 91.1 | 87.4 | 90.3 | 95.1 | 98.8 | 100.0 |
| selective | incremental | 320.8 | 310.4 | 325.2 | 334.2 | 331.7 | 341.9 |
| shared | batch | 303.5 | 183.8 | 185.8 | 286.3 | 207.5 | 211.8 |
| inactive | batch | 177.3 | 163.3 | 167.6 | 182.5 | 182.6 | 180.1 |
| replacement | batch | 198.5 | 221.4 | 229.5 | 211.0 | 237.3 | 240.3 |
| opposed | batch | 212.7 | 201.6 | 206.0 | 226.3 | 226.9 | 223.4 |
| disputed | batch | 325.3 | 202.4 | 206.7 | 307.0 | 219.0 | 225.0 |
| combined | batch | 105.1 | 112.2 | 114.8 | 110.4 | 119.5 | 122.2 |
| gaps | batch | 104.5 | 111.6 | 114.0 | 109.0 | 118.4 | 121.2 |
| unwatched | incremental | 257.0 | 266.5 | 262.5 | 272.9 | 287.7 | 279.4 |
| mixed | batch | 629.4 | 461.5 | 472.5 | 594.8 | 488.0 | 498.0 |
| deep | batch | 667.8 | 275.6 | 281.2 | 598.3 | 289.4 | 299.0 |
| long | batch | 2,374.7 | 1,753.6 | 1,792.5 | 2,324.8 | 1,829.4 | 1,871.1 |

The [driver](peers.py) checks all three Python methods against the [reference](reference.py). It sends the resulting test vectors to an independent [JavaScript reader](peer.mjs). The reader compares both wire encodings and validates the later correction. The timed path starts with the same saved watch and a prepared PWJ1 update each time. It includes verification, evaluation, report generation and reading each watched receipt. Setup, IPC, fixture loading and equality checks are outside the timer. Each method gets nine warm-ups followed by 27 observations. Starting positions rotate. These measurements are local observations, with no performance assertion in CI.

## Repeat

Run with Python 3.11–3.14 and Node.js 22+. Use the same order of schedules as the [Python study](RESULTS.md).

```sh
PYTHONPATH=src python3 -m experiments.watch_batch.peers
PYTHONPATH=src python3 -m experiments.watch_batch.peers --vectors > vectors.json
node experiments/watch_batch/peer.mjs < vectors.json
PYTHONPATH=src python3 -m experiments.watch_batch.peers --timing
```

The canonical vectors including the final newline have SHA-256 `e79ac0c437395118ef831e81b0927625e71132894320e258421a53bc032bf5a3`. Timings vary.
