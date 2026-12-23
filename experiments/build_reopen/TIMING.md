# Time to reopen a saved review

In the two-job SQLite demo, checking both journals and the active
permissions took **2.83 ms at the median** for an unchanged review.
When the first record changed, the reader stopped before opening the
second journal and took 1.73 ms. These are warm local measurements on
one Apple M5 Mac with Python 3.12.13 and SQLite 3.53.4.

## What each check costs

The [scripted comparison](RESULTS.md) uses in-memory callbacks to make
the same changes visible to each policy. The first three policies
reuse verified data. The fourth reconstructs the original packets,
checks the permissions around each read and checks the live rows.
A timed call includes the method's own decisions and construction of
its return value. The cache column measures just a Python function
call and a dictionary lookup. It is a lower bound for replay.

| Reader | Supported second reply, median / p95 (µs) | Second reply must be withheld, median / p95 (µs) |
| --- | ---: | ---: |
| Saved files already in memory | 0.33 / 0.46 | 0.29 / 0.46 |
| Refresh second | 28.04 / 32 | 27.29 / 36 |
| Check both permissions, cache first record | 27.58 / 32 | 20.54 / 29 |
| Recheck both records | 1,869 / 3,034 | 1,799 / 2,821 |

Groups use the requested display rule even when a reader gives the wrong
answer. Each of the 672 schedules has a warmup and four timed rounds,
rotating which reader runs first. Each method has 384 observations in
the supported group and 2,304 in the withheld group. Host setup and
checking the measured outputs are outside each timed interval.

The extra time bought detection of faults in the first journal that
checking its approval alone missed. Outside the isolated first-record
faults, checking both approvals with the first row cached gave the same
display decisions here. The faster scripts trust more of the previous
work. None implements independent verification of the whole received
packet chain.

## SQLite measurements

The [demo](../../examples/build_reopen_demo.py) has two jobs. Each check
opens the authorized local databases read-only, observes their file
identities and SQLite versions, and rereads a single file containing both
approvals at each sample. The old packets, bookmark and captures are
already in memory. Process startup and construction of the journals are
excluded. One warmup per scenario precedes 30 rounds in rotating order.

| Scenario | Median (ms) | p95 (ms) |
| --- | ---: | ---: |
| Current | 2.83 | 2.98 |
| Permission renewed | 2.82 | 2.98 |
| First answer revised | 1.73 | 1.80 |
| Second answer corrected | 2.83 | 2.96 |
| Second journal has a gap | 2.83 | 2.98 |
| First permission withdrawn | 1.14 | 1.22 |
| Second permission withdrawn | 1.12 | 1.20 |
| Missing second journal | 1.91 | 2.00 |
| Substituted journal | 2.30 | 2.44 |
| New capture history | 1.13 | 1.18 |

The p95 is the nearest-rank 95th percentile. These timings do not
predict cold reads, remote service latency or performance on low-end
hardware. The two tables use different workloads.

## Repeat locally

From the checkout with Python 3.11 or later, run the [timer](timing.py).

```sh
timing_file=$(mktemp)
PYTHONPATH=src python3 -m experiments.build_reopen.timing > "$timing_file"
echo "$timing_file"
```

The JSON contains nanosecond samples and a summary. Timing varies by
machine and load. The SHA-256 of the original local file, including its
trailing newline, is
`e4cd8ade187d957ac0b0e7e985f38c35ba0736703a7b9540e1b03061e8eee288`.
