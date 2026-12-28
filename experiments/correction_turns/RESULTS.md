# Earlier review for independent follow-ups costs older work time

All **27,648** scheduled decisions in the 128 planned trials were confirmed.
Reopening and replaying every submission recovered the same conversation,
selection and sequence within each trial. The restart profile lost 128
ticket handles. Each retried submission returned its original decision.
An independent event replay reproduced the ordering checks and aggregates.

## Where it helped

With one logical CPU and 90 ms between waves, Strict confirmed **0 of 192**
independent follow-ups within 20 ms. Allowing two turns raised that count
to **107**. For later replies the median of each trial's median wait from
save to first authorization attempt fell from 37.14 ms to 11.85 ms. For
earlier replies the wait rose from 22.57 ms to 33.63 ms. Earlier on-time
confirmations fell from 100 to 78 of 672. The gain across both cohorts
was 85, leaving 679 of 864 still late.

The unchanged fair outbox confirmed 118 earlier replies on time in that
profile and used less CPU. Strict adds route checks even when it keeps
the same decision order. Compare One and Two with Strict to isolate the
scheduling choice as far as the shared machine allows.

With overlapping waves on one CPU, Two improved timely follow-ups from 0
to 76. Both policies filled all 64 sender slots. The earlier p99 rose from
169.88 to 179.48 ms. A bounded number of bypasses gives no time guarantee.
The [ordered driver](../../docs/correction-turns.md) defaults to Strict.
Choose a higher limit only for genuinely independent work and a measured
reason to change its order.

## Where it failed

When each pair of follow-ups needed the fourth earlier reply from the
same caller, **none of the 1,536 linked follow-ups** met the target in the
planned study. The driver still let them pass unrelated work after the
prerequisite. Earlier dependency checks take time too. Real applications
must know whether the prerequisite succeeded.

Ordering changes what someone sees in the review history. On one CPU,
Two moved 772 of 864 global sequence positions relative to Strict on the
spaced profile. A replay preserved those new positions. A downstream system
that requires the original chronology should keep the related replies in
one group.

## Deadlines and delays

Each row covers four trials of 216 replies, with 672 earlier and 192 later
arrivals in total. Earlier and Later count confirmations within 20 ms of
intended arrival. The four delay columns give medians across trials in ms.
P99 measures arrival through receipt collection. Wait measures median time
from the return of the save to the start of the first authorization attempt.
The [plan](PLAN.md) specifies the workloads, shuffled cases and method order.

| CPUs | Profile | Method | Earlier | Later | Total | Earlier p99 | Later p99 | Earlier wait | Later wait |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Spaced | Fair | 118 | 0 | 118 | 47.68 | 47.76 | 22.82 | 37.54 |
| 1 | Spaced | Strict | 100 | 0 | 100 | 49.50 | 50.84 | 22.57 | 37.14 |
| 1 | Spaced | One | 81 | 86 | 167 | 53.57 | 31.03 | 31.38 | 14.30 |
| 1 | Spaced | Two | 78 | 107 | 185 | 54.50 | 27.02 | 33.63 | 11.85 |
| 1 | Linked | Fair | 131 | 0 | 131 | 48.86 | 50.20 | 22.39 | 39.49 |
| 1 | Linked | Strict | 97 | 0 | 97 | 51.83 | 53.30 | 23.48 | 39.68 |
| 1 | Linked | One | 81 | 0 | 81 | 56.71 | 47.04 | 24.47 | 28.55 |
| 1 | Linked | Two | 88 | 0 | 88 | 56.17 | 41.25 | 24.22 | 26.61 |
| 1 | Stream | Fair | 19 | 0 | 19 | 151.83 | 154.26 | 68.84 | 73.86 |
| 1 | Stream | Strict | 19 | 0 | 19 | 169.88 | 171.58 | 75.32 | 80.56 |
| 1 | Stream | One | 11 | 43 | 54 | 186.74 | 115.95 | 96.09 | 12.62 |
| 1 | Stream | Two | 14 | 76 | 90 | 179.48 | 103.03 | 94.69 | 7.35 |
| 1 | Restart | Fair | 22 | 0 | 22 | 157.04 | 158.83 | 71.42 | 73.82 |
| 1 | Restart | Strict | 15 | 0 | 15 | 156.38 | 157.48 | 72.51 | 75.96 |
| 1 | Restart | One | 14 | 50 | 64 | 162.02 | 100.05 | 89.12 | 10.80 |
| 1 | Restart | Two | 15 | 58 | 73 | 165.24 | 93.21 | 90.28 | 6.67 |
| 4 | Spaced | Fair | 86 | 0 | 86 | 44.77 | 44.08 | 20.29 | 34.36 |
| 4 | Spaced | Strict | 107 | 0 | 107 | 46.38 | 47.87 | 20.56 | 33.27 |
| 4 | Spaced | One | 52 | 96 | 148 | 47.49 | 27.74 | 27.07 | 13.31 |
| 4 | Spaced | Two | 74 | 149 | 223 | 47.30 | 23.37 | 26.87 | 11.25 |
| 4 | Linked | Fair | 113 | 0 | 113 | 41.68 | 41.33 | 20.07 | 31.81 |
| 4 | Linked | Strict | 99 | 0 | 99 | 43.76 | 43.99 | 20.33 | 33.88 |
| 4 | Linked | One | 110 | 0 | 110 | 48.16 | 39.28 | 20.59 | 26.07 |
| 4 | Linked | Two | 85 | 0 | 85 | 48.95 | 36.37 | 20.71 | 24.35 |
| 4 | Stream | Fair | 42 | 0 | 42 | 124.89 | 126.45 | 35.77 | 47.49 |
| 4 | Stream | Strict | 34 | 0 | 34 | 84.77 | 84.68 | 42.56 | 53.14 |
| 4 | Stream | One | 20 | 133 | 153 | 90.04 | 35.94 | 51.93 | 7.85 |
| 4 | Stream | Two | 17 | 155 | 172 | 88.56 | 31.27 | 55.23 | 5.43 |
| 4 | Restart | Fair | 32 | 0 | 32 | 82.91 | 82.66 | 41.95 | 52.63 |
| 4 | Restart | Strict | 32 | 0 | 32 | 92.83 | 93.02 | 46.44 | 56.46 |
| 4 | Restart | One | 17 | 76 | 93 | 123.40 | 58.70 | 70.35 | 9.38 |
| 4 | Restart | Two | 16 | 132 | 148 | 119.54 | 52.24 | 67.57 | 5.22 |

## Paired changes relative to Strict

Gained and lost count individual replies that crossed the deadline on
matched schedules. An inversion counts a pair in one caller reviewed in
reverse arrival order. Changed counts individual sequence positions that
differ from Strict. Concurrent service across callers can also move a
position. All actual selections were checked independently of their order.

| CPUs | Profile | Method | Gained | Lost | Net | Inversions | Changed |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Spaced | Fair | 41 | 23 | 18 | 0 | 0 |
| 1 | Spaced | One | 101 | 34 | 67 | 1064 | 772 |
| 1 | Spaced | Two | 124 | 39 | 85 | 1162 | 772 |
| 1 | Linked | Fair | 44 | 10 | 34 | 0 | 0 |
| 1 | Linked | One | 23 | 39 | -16 | 480 | 544 |
| 1 | Linked | Two | 19 | 28 | -9 | 576 | 480 |
| 1 | Stream | Fair | 2 | 2 | 0 | 0 | 0 |
| 1 | Stream | One | 44 | 9 | 35 | 2192 | 848 |
| 1 | Stream | Two | 77 | 6 | 71 | 2240 | 848 |
| 1 | Restart | Fair | 7 | 0 | 7 | 0 | 0 |
| 1 | Restart | One | 50 | 1 | 49 | 2174 | 848 |
| 1 | Restart | Two | 59 | 1 | 58 | 2258 | 848 |
| 4 | Spaced | Fair | 14 | 35 | -21 | 0 | 0 |
| 4 | Spaced | One | 102 | 61 | 41 | 1136 | 808 |
| 4 | Spaced | Two | 160 | 44 | 116 | 1184 | 784 |
| 4 | Linked | Fair | 30 | 16 | 14 | 0 | 0 |
| 4 | Linked | One | 34 | 23 | 11 | 480 | 480 |
| 4 | Linked | Two | 18 | 32 | -14 | 576 | 480 |
| 4 | Stream | Fair | 14 | 6 | 8 | 0 | 0 |
| 4 | Stream | One | 133 | 14 | 119 | 1976 | 848 |
| 4 | Stream | Two | 155 | 17 | 138 | 2090 | 848 |
| 4 | Restart | Fair | 3 | 3 | 0 | 0 | 144 |
| 4 | Restart | One | 76 | 15 | 61 | 2108 | 848 |
| 4 | Restart | Two | 132 | 16 | 116 | 2174 | 848 |

## Worst waits and resource use

Worst gives the maximum confirmation delay in ms for Atlas, Birch, Cedar
and Delta respectively. Peak counts saved, unconfirmed inputs. Full counts
passes that found the sender full with more input due. The remaining
columns use trial medians. CPU is process time through close, files combine
both SQLite databases, writes come from Linux process accounting and RSS
is peak resident process memory before audit. These counters cannot establish
physical write amplification, energy use or device requirements.

| CPUs | Profile | Method | Worst by caller (ms) | Peak | Full | CPU ms | Files KiB | Writes MiB | RSS MiB |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Spaced | Fair | 55.46 / 53.37 / 53.96 / 54.94 | 36 | 0 | 77.61 | 198 | 14.69 | 32.88 |
| 1 | Spaced | Strict | 63.77 / 64.46 / 62.90 / 63.77 | 36 | 0 | 87.59 | 198 | 14.68 | 32.69 |
| 1 | Spaced | One | 63.99 / 64.86 / 63.14 / 63.99 | 36 | 0 | 84.08 | 198 | 14.61 | 32.62 |
| 1 | Spaced | Two | 99.40 / 99.40 / 101.72 / 109.89 | 41 | 0 | 92.95 | 198 | 14.77 | 32.81 |
| 1 | Linked | Fair | 53.44 / 53.90 / 54.86 / 54.86 | 36 | 0 | 77.22 | 198 | 14.71 | 32.31 |
| 1 | Linked | Strict | 55.67 / 55.67 / 56.84 / 57.45 | 36 | 0 | 87.33 | 198 | 14.64 | 32.12 |
| 1 | Linked | One | 251.64 / 251.64 / 251.64 / 255.01 | 64 | 33 | 90.79 | 200 | 14.79 | 32.06 |
| 1 | Linked | Two | 59.02 / 57.84 / 58.48 / 58.48 | 36 | 0 | 91.04 | 198 | 14.69 | 32.25 |
| 1 | Stream | Fair | 177.67 / 177.67 / 177.08 / 177.29 | 64 | 218 | 85.94 | 212 | 16.15 | 31.81 |
| 1 | Stream | Strict | 256.92 / 256.92 / 254.71 / 256.05 | 64 | 199 | 104.72 | 212 | 16.08 | 31.62 |
| 1 | Stream | One | 217.88 / 218.50 / 216.82 / 216.82 | 64 | 103 | 100.83 | 212 | 16.16 | 31.56 |
| 1 | Stream | Two | 206.70 / 207.22 / 206.70 / 206.70 | 64 | 92 | 99.85 | 210 | 16.02 | 31.75 |
| 1 | Restart | Fair | 231.74 / 231.74 / 232.35 / 231.74 | 64 | 260 | 92.63 | 212 | 16.21 | 32.38 |
| 1 | Restart | Strict | 190.72 / 191.85 / 192.41 / 190.72 | 64 | 205 | 103.85 | 212 | 16.27 | 32.12 |
| 1 | Restart | One | 189.43 / 189.98 / 189.43 / 183.92 | 64 | 119 | 101.95 | 212 | 16.08 | 32.06 |
| 1 | Restart | Two | 209.34 / 209.34 / 206.60 / 205.56 | 64 | 127 | 104.08 | 214 | 16.08 | 32.31 |
| 4 | Spaced | Fair | 57.10 / 55.92 / 56.30 / 56.39 | 36 | 0 | 85.06 | 196 | 14.70 | 32.75 |
| 4 | Spaced | Strict | 50.61 / 48.10 / 49.87 / 49.50 | 36 | 0 | 98.60 | 196 | 14.80 | 32.56 |
| 4 | Spaced | One | 75.73 / 73.48 / 74.71 / 75.73 | 36 | 0 | 92.96 | 196 | 14.77 | 32.50 |
| 4 | Spaced | Two | 54.00 / 54.00 / 54.96 / 55.69 | 36 | 0 | 95.36 | 198 | 14.82 | 32.68 |
| 4 | Linked | Fair | 42.00 / 42.58 / 43.24 / 43.28 | 36 | 0 | 81.45 | 198 | 14.77 | 32.25 |
| 4 | Linked | Strict | 47.36 / 49.36 / 47.24 / 47.24 | 36 | 0 | 93.94 | 196 | 14.66 | 32.06 |
| 4 | Linked | One | 49.32 / 49.99 / 48.88 / 48.70 | 36 | 0 | 91.57 | 196 | 14.70 | 32.00 |
| 4 | Linked | Two | 50.76 / 51.71 / 52.50 / 51.17 | 36 | 0 | 92.50 | 198 | 14.62 | 32.12 |
| 4 | Stream | Fair | 151.26 / 151.95 / 149.83 / 150.56 | 64 | 81 | 116.42 | 212 | 15.39 | 31.75 |
| 4 | Stream | Strict | 131.47 / 132.71 / 132.71 / 133.06 | 64 | 130 | 100.35 | 212 | 15.43 | 31.56 |
| 4 | Stream | One | 111.07 / 111.89 / 110.00 / 111.07 | 64 | 0 | 98.72 | 210 | 15.35 | 31.50 |
| 4 | Stream | Two | 98.41 / 99.02 / 97.70 / 101.92 | 64 | 4 | 97.71 | 210 | 15.20 | 31.68 |
| 4 | Restart | Fair | 123.41 / 124.36 / 122.48 / 123.41 | 64 | 176 | 85.81 | 212 | 15.75 | 32.25 |
| 4 | Restart | Strict | 133.95 / 135.07 / 133.26 / 133.26 | 64 | 158 | 108.07 | 212 | 15.70 | 32.06 |
| 4 | Restart | One | 197.45 / 198.24 / 198.92 / 197.45 | 64 | 72 | 116.72 | 212 | 16.01 | 32.00 |
| 4 | Restart | Two | 146.43 / 148.43 / 142.12 / 139.60 | 64 | 53 | 116.97 | 210 | 15.86 | 32.18 |

## Recovery and limits

Every interruption abandoned four pending tickets. The median pause for
Strict was 4.54 ms with one CPU and 3.94 ms with four. The host checked
the committed choices after the reviewer drained, then explicitly recovered
uncertain work. The [restart tests](../../tests/test_correction_turns_restart.py)
also cover an unconfirmed Show all reply holding its expanded answer across
callers, a stalled caller and a lost receipt after a bypass. The
[driver tests](../../tests/test_correction_turns.py) cover a denied advance,
a wrong independence declaration stopped by the host, sustained follow-ups,
a cleanup failure and revocation. An incorrect host that also omits the
prerequisite check can still send work out of order.

Measurements used Python 3.12.15 and SQLite 3.46.1 in Linux arm64 containers
with 128 MiB, swap and network disabled, on one Apple M5. The host also ran
local correctness checks during part of the single-CPU collection. All
outliers remain, including a 255.01 ms linked confirmation. Only four
shuffles were timed per condition. No model selection, human review time
or physical low-cost PC was measured.

### Additional 64 MiB repetition

After seeing the single-CPU variability, we repeated the same 64 trials
with one CPU and a 64 MiB container limit, without scheduling competing
test jobs. Both memory and background activity differed. The difference
cannot be attributed to memory alone. Keep this repetition separate from
the planned sample.

All 13,824 decisions replayed correctly. The container peaked at 63.80 MiB
and recorded zero memory-limit hits and zero out-of-memory events. This
budget included the Python coordinator and trial process, excluding the
host OS, graphical app and language model. Two improved timely independent
follow-ups in all three profiles, at the cost of earlier replies. The
counts varied considerably between runs.

| Profile | Method | Earlier | Later | Total | Earlier p99 ms | Later p99 ms | Worst ms | CPU ms | Retries |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Spaced | Fair | 86 | 0 | 86 | 46.49 | 45.75 | 47.40 | 88.00 | 0 |
| Spaced | Strict | 61 | 0 | 61 | 46.77 | 46.81 | 48.36 | 98.20 | 0 |
| Spaced | One | 32 | 102 | 134 | 51.16 | 29.01 | 52.32 | 98.12 | 0 |
| Spaced | Two | 25 | 179 | 204 | 51.09 | 20.64 | 54.46 | 97.78 | 0 |
| Linked | Fair | 84 | 0 | 84 | 46.42 | 46.37 | 47.27 | 88.79 | 0 |
| Linked | Strict | 77 | 0 | 77 | 48.98 | 49.40 | 65.72 | 97.56 | 0 |
| Linked | One | 96 | 1 | 97 | 52.34 | 43.57 | 57.48 | 95.33 | 0 |
| Linked | Two | 76 | 0 | 76 | 52.49 | 39.77 | 53.55 | 99.55 | 0 |
| Stream | Fair | 37 | 0 | 37 | 81.30 | 81.51 | 96.32 | 75.09 | 0 |
| Stream | Strict | 39 | 0 | 39 | 84.27 | 83.81 | 109.47 | 86.41 | 0 |
| Stream | One | 21 | 126 | 147 | 86.66 | 34.65 | 152.42 | 84.46 | 0 |
| Stream | Two | 16 | 148 | 164 | 88.29 | 32.35 | 105.85 | 85.02 | 0 |
| Restart | Fair | 34 | 0 | 34 | 88.54 | 88.31 | 125.25 | 80.02 | 16 |
| Restart | Strict | 38 | 0 | 38 | 84.06 | 84.12 | 86.26 | 88.07 | 16 |
| Restart | One | 18 | 115 | 133 | 92.20 | 39.45 | 95.91 | 88.51 | 16 |
| Restart | Two | 17 | 136 | 153 | 96.00 | 40.29 | 107.38 | 89.71 | 16 |

## Reproduce

From the repository root, the first command after setup runs 16 short
correctness checks. The last command records 64 trials on the current
machine. Keep the raw events local.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_turns
python3 -m experiments.correction_turns --measure > turns-local.json
```

The [runner](runner.py), [scorer](study.py), [ordered driver](../../src/premisewire/correction_turns.py),
plan and previous study have combined fingerprint
`3eca02ae41abe02e2133ae7ed9b56e1378aa7fedbb95cb9cfb503b5fa644a32c`.
Each call records caller index, scheduled arrival, save return, final
admission, final ticket completion, collection, decision sequence,
authorization attempts and service starts. Times use nanoseconds since
the start of dispatch. The earlier study inputs remain unchanged.
