# When the second reader misses an update

29 December 2026 · [Fixed comparison](PLAN.md) · [Offline example](../../docs/correction-answer.md)

**Check the live publication pin and recover the missing reports when
permitted.** On 32 synthetic sequences, refreshing showed all 256 answers
that were available and withheld the other 64. The last-answer cache
displayed 128 stale results. Of those, 56 had a wrong verdict. A pin check
alone kept the cache from showing anything stale but left 160 available
answers hidden.

## What the reader could see

Each sequence had ten display requests. In one request a new publication
was known but the missing reports could not be retrieved. Another request
had no read grant. That leaves eight opportunities per sequence to display
a verified answer. The [sequence generator](cases.py) varied the original
reports, the edit, the next Audit result and its delivery order.

| Method | Displayed | Refused | Avoidable refusals | Stale | Wrong verdict | Wrong counts | Without permission |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Last answer | 224 | 96 | 64 | 128 | 56 | 112 | 0 |
| Pinned cache | 96 | 224 | 160 | 0 | 0 | 0 | 0 |
| Local | 128 | 192 | 128 | 0 | 0 | 0 | 0 |
| Refresh | 256 | 64 | 0 | 0 | 0 | 0 | 0 |

A stale pin can accompany a correct verdict. For example, a second
failure report changes the count while the verdict can stay refuted.
An unrelated publication can change only the pin. Wrong verdicts,
wrong counts and stale results overlap.

All four methods consulted live access. Both caches kept the last verified
answer from a complete push. The pinned cache also required the current
pin. The local reader recomputed from its SQLite journal, allowing it to
answer under a new grant even when its old display had expired. Refresh
also had an on-demand way to obtain missing publications. Its availability
gain depends on that extra access. A cache with a similar recovery path
could also catch up.

The [Python replay](replay.py) reopened the stores and tested the late
frame against the saved recovery. A [Node.js reader](peer.mjs) checked
the 256 packets and renderings, independently refused the remaining 64
requests and rejected the first answer on all later reads. A separate
local implementation of the plan matched all 28 outcome counts.

## Cost of catching up

Three runs repeated the same scripted cases on one Linux arm64 virtual
CPU with Python 3.12.15, a 64 MiB container limit, no swap and no network.
Each row covers 128 successful local reads, 192 already-current refreshes
and 64 successful recoveries. Times are median and 95th percentile in
milliseconds. RSS is the peak resident size of the Python process.

| Run | Local median | Local p95 | Current median | Current p95 | Recovery median | Recovery p95 | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.317 | 0.353 | 0.320 | 0.367 | 1.050 | 34.131 | 27.8 |
| 2 | 0.315 | 0.354 | 0.317 | 0.366 | 1.088 | 34.166 | 27.7 |
| 3 | 0.315 | 0.371 | 0.315 | 0.377 | 1.071 | 2.121 | 27.7 |

The two recovered updates per sequence were 105 and 63 bytes. The
recovery clock includes generating the missing update from an in-memory
source journal and saving it to local SQLite. The slowest recovery took
36.7 ms. The spread in the upper tail deserves a larger sample before
setting a latency target. Grant reads used in-memory state. No network,
long journal, real access service or physical low-end PC was measured.
The requests share a script. Their error rates cannot estimate the
frequency of missed deliveries in a customer's system.

## Reproduce

Run with Python and Node.js 22 or later to check the outcomes and peer.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_answers
```

For timings on Linux, constrain the process to one available CPU. The
following example uses CPU 0. The timed run omits Node.js. To match the
memory setting, run inside a container limited to 64 MiB with swap off.

```sh
export PYTHONPATH=src
taskset -c 0 python3 -m experiments.correction_answers --measure
```

The [study fingerprint](study.py) was
`f51bf0ce660ecd50b3d57d3e593b9579d5e10e59b452069ad36e9a58ed22470e`.
Only aggregates are printed. The generated journals, raw evidence and
intermediate packets stay local.

## Replaying after the reader update

For the measured source use the [original checkout](https://github.com/Abhishekpundir23/premisewire/tree/242a20475da7ac3f1e5d8f1a09ca7719b0a1c43f/experiments/correction_answers).
Version 0.87.0 shares live checks with the prepared reader. This changed
the implementation fingerprint to
`c00e78ec76b88864e3a1b9e01e6a85f68f6124f36f26aecbe85148ecf0344215`.
The deterministic replay matched every other field of the earlier result.
The timings above remain those of the original run.
