# Refreshing an entire dashboard from one publication

The optional [group reader](../../docs/correction-group.md) met the
[planned criteria](PLAN.md). For 32 approvals and 2,048 events, median
recovery fell from 408.77 ms to 53.04 ms. Reading the current dashboard
again fell from 365.55 ms to 11.59 ms. Those ratios are **7.7× for
recovery** and **31.6× for repeat reads**. Both methods fetched one
update. The main difference was how many times each reconstructed and
checked the same journal.

**Use this only when all rows belong together.** Denying one approval
withheld the entire panel, even when other answers could be read
independently. For a dashboard with independent sections, decide which
claims belong in the same permission check before adopting this method.

## What was compared

One QA writer corrected each export report in a separate approved edit.
The final publication introduced a conflicting Audit report for the
last export. Both methods missed that delivery. Each had its own
receiving store, observer, prepared readers and permission connection.
A single synchronous host controlled the source and permission changes.

The individual method called each [prepared reader](../../docs/prepared-correction.md)
in turn on the same store, checking the full ordered grant before and
after the display as well. The group method sampled the ordered grant
twice, with one additional sample after each fetch, and counted all
claims in one pass. The measured difference includes the access checks,
SQLite reads, counting and construction of the answer. It cannot be
attributed to a single optimization.

## Timing and memory

The table shows **median / maximum milliseconds for a complete panel**
over 12 pairs per condition. Recovery includes applying the missing
update. Repeat reads use a current receiving store. Restart includes
reopening the observer and store, preparing the approvals again and
computing the answers with the host process and grant connection warm.

| Events | Approvals | Method | Recovery ms | Repeat ms | Restart ms |
| ---: | ---: | --- | ---: | ---: | ---: |
| 128 | 2 | individual | 5.12 / 5.31 | 1.75 / 1.99 | 4.03 / 4.27 |
| 128 | 2 | group | 4.15 / 4.35 | 0.85 / 0.96 | 3.14 / 4.16 |
| 128 | 8 | individual | 10.93 / 11.89 | 7.31 / 7.72 | 12.15 / 12.58 |
| 128 | 8 | group | 4.46 / 4.63 | 0.94 / 1.01 | 5.77 / 5.98 |
| 128 | 32 | individual | 42.24 / 88.49 | 37.72 / 40.93 | 73.82 / 88.93 |
| 128 | 32 | group | 5.69 / 42.50 | 1.33 / 1.41 | 37.36 / 41.25 |
| 2048 | 2 | individual | 63.32 / 117.60 | 22.20 / 26.09 | 49.25 / 55.38 |
| 2048 | 2 | group | 52.06 / 106.82 | 11.13 / 14.90 | 39.11 / 44.49 |
| 2048 | 8 | individual | 130.96 / 191.99 | 89.53 / 135.41 | 119.95 / 246.41 |
| 2048 | 8 | group | 52.61 / 77.70 | 11.20 / 16.78 | 40.67 / 68.00 |
| 2048 | 32 | individual | 408.77 / 597.61 | 365.55 / 553.48 | 428.84 / 634.77 |
| 2048 | 32 | group | 53.04 / 85.56 | 11.59 / 17.29 | 72.53 / 109.80 |

No individual run recovered faster than its matched group. The
two-answer benefit was smaller. One two-answer group at 2,048 events
took 106.82 ms to recover. These measurements establish no deadline.

For a panel of N approvals the individual path reconstructed the saved
journal N + 1 times on recovery and N times on a repeat or restart.
The group path did so twice on recovery and once on repeat or restart.
The additional load during recovery opens a session at the exact saved
pin. The [replay](replay.py) counts actual calls to the store's checked
read routine, including internal session work. Both paths fetched one
62-byte suffix on recovery and nothing on subsequent reads. The encoded
groups were 941, 3,329 and 12,903 bytes for 2, 8 and 32 approvals.

Peak process RSS across the three passes was 43,120 KiB, including both
methods, the synthetic publisher and the test harness. One container
reached its 64 MiB limit including file cache, with no recorded
out-of-memory kill. There is no separate per-method RSS estimate.

## Evidence and refusals

All 72 pairs produced identical canonical bytes for recovery, repeat
and restart. Their 1,008 answer positions agreed with fresh historical
verification. In a separate [peer replay](peer.mjs), Node.js checked
84 answers across six groups and rejected all 18 altered grants,
changed counts and reordered packets. Three shorter histories also
advanced during the last access check. Each caused a refusal.

Each pair included four further group refusal probes outside the timers.

| Probe | Complete groups withheld | Expected behavior |
| --- | ---: | --- |
| Missing update | 72 | Keep the original store pin |
| Permission withdrawn during fetch | 72 | Do not apply the delivery |
| One row denied before display | 72 | Withhold the entire panel |
| Grant renewed during the final check | 72 | Retry with fresh permission |

In the third probe only, we independently requested every unaffected
answer. **936 of 1,008 rows** were still available. That is 1, 7 or 31
per panel depending on size. This is the cost of a deliberate all-or-none
display policy under a scripted denial. It does not estimate incident
frequency or imply that those answers may be disclosed without a new
host decision.

## Reproduce

Run the six-group comparison with Python and Node.js 22 or later from
the checkout. The synthetic peer exchange stays in memory.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_group
```

The study fingerprint is
`4239d61d116e2bf35b8fc7958fb17a44c1282fc7d8dbc10ed03da5984209b1f2`.
Each [pass](study.py) shuffles the same 24 pairs, varying history size,
number of approvals, the SQLite journal mode and method order. For
timings use a fresh one-CPU Linux process per pass. This example assumes
CPU 0 is available.

```sh
export PYTHONPATH=src
for pass in 0 1 2
do
    taskset -c 0 python3 -B -W error -m experiments.correction_group --measure "$pass"
done
```

We used Python 3.12.15 in Linux ARM64 containers on a shared Mac with
64 MiB, no swap and no network. The timers excluded publication, the
original setup, peer checks, wire encoding and separate scoring. These
synthetic results cover a local reasoning workflow. They cannot predict
model inference time, network delivery or performance on a physical
low-end PC.
