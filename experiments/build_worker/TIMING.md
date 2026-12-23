# How long does a second process take to reopen the review?

## Measurement plan

Use the first eight [scheduled cases](PLAN.md), including two that need
no journal access. Compare the same Python direct and cached calls with
the Node.js reader talking to the Python owner over a new Unix socket
per lookup. Reuse one Node.js process and one server. Supply the reader
and worker with the same in-memory decisions for each case. Leave the
two changes during a read and the three transport controls to the
[correctness study](RESULTS.md).

Warm up with two rounds. Run 36 measured rounds of eight cases. Rotate
the first case and cycle through all six orders of the three methods for
each case. Measure elapsed nanoseconds for one refresh, including any
connection, waiting, journal access and response validation. Use
perf_counter_ns in Python and hrtime.bigint in Node.js. Exclude fixture
creation, process startup, driver messages, time spent waiting for the next
trial, result comparison and independent receiver verification. The
Python methods also encode the two original packets from fixture objects.
The Node.js client already has those bytes in memory.

Check full packets outside timing. The cache can serve two unsupported
findings and miss three replacements per round. Record every sample
including those mistakes. Verify the number of lookups and check that
the saved files stay unchanged. Report median and nearest-rank 95th
percentile by method and the paired median difference between worker and
direct within each block. Separate the four available cases, two failed
lookups and two cases that skip the lookup. Keep the raw timing log local.

Run this from the checkout with the package installed, Node.js 22 or newer
and a private directory available under /tmp on macOS or Linux.

```sh
python3 -m experiments.build_worker.timing > worker-timing.json
```

The two live paths have different validation work. The worker additionally
samples its own authority twice, monitors SQLite during the read and verifies
the journal before returning positions. This comparison measures complete
application calls. It cannot isolate socket overhead or predict performance
under concurrent traffic.

## One local run

On an arm64 Mac with CPython 3.12.13, SQLite 3.53.4 and Node.js v26.5.0,
the worker added a median **1.011 ms** on the 144 blocks that returned
an answer. The cheaper cache missed all three replacements and still
displayed a result on both failed lookups in each round. Use the timing
of the cache only alongside its errors.

All times are milliseconds. The last column takes the median of the
288 paired differences or the corresponding subset. This can differ
from subtracting the two medians.

| Group | Blocks | Direct | p95 | Worker | p95 | Cache | p95 | Worker minus direct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 288 | 5.915 | 6.443 | 6.377 | 7.573 | 3.448 | 3.561 | 0.440 |
| Supported | 144 | 6.328 | 6.480 | 7.334 | 7.678 | 3.456 | 3.557 | 1.011 |
| Failed lookup | 72 | 5.413 | 5.548 | 4.370 | 5.567 | 3.499 | 3.586 | -1.057 |
| No lookup | 72 | 2.568 | 2.657 | 0.786 | 0.902 | 2.566 | 2.644 | -1.771 |

When the reader skipped the lookup, only the local runtime and input
checks contributed to its decision. The negative differences in these
rows cannot establish a transport speedup. This single warm run did
not measure cold startup, parallel demand, authorization service time
or reviewer effort. The mix of cases was chosen for coverage.

The SHA-256 of the local JSON log, including its final newline, was
`355cc709b1da114a05f53434f31480a797d14381814d8e2043ae1cf0ec79ba93`.
Timings and log digests will vary across runs.
