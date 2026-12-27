# Faster storage leaves a wait for review

All **41,472** scheduled replies across 192 trials were confirmed. Reopening
each review log and replaying every submission preserved the original
sequences, choices and conversations. Every reopened sender was empty.
These are repeated measurements of delivery on 216 synthetic conversations
with the intended answers supplied in advance.

## Results at a glance

- **Save a burst together.** With one CPU, taking all due replies in one
  transaction cut median trial p99 time to durable storage from 17.27 ms
  to 6.36 ms, a 63% reduction. With four CPUs it fell from 19.32 ms to
  6.55 ms, a 66% reduction. The grouped path was faster on this measure
  in all 16 matched burst trials.
- **Dispatch earlier.** On one CPU, saving up to four together and then
  pumping raised timely burst confirmations from 156 to 194 out of 1,728
  compared with saving the full wave together. The cost was a longer
  p99 delay before inputs were safe to release, 11.35 ms against 6.36 ms.
  Even the higher count amounts to only 11.2% on time.
- **Check the slow cases.** On one CPU, grouping all due burst replies
  improved median trial p99 confirmation from 61.13 to 53.90 ms. The
  single slowest confirmation increased from 63.63 to 75.41 ms. On four
  CPUs, grouping all paced replies missed one deadline and the individual
  path missed none. The original four shuffles and four new ones are all
  included.
- **Storage writes.** Grouping a full burst used 48 intake transactions
  over eight trials instead of 1,728. Median process writes on one CPU fell
  from 20.51 to 14.74 MiB per trial. The reviewer and the sender still made
  other writes for each action.

## Later replies waited behind earlier work

Each follow-up wave scheduled 28 replies and then eight more 5 ms later.
Across both CPU settings and all four methods, **zero of the 3,072 later
arrivals** met the 20 ms confirmation target. The fair sender allows one
outstanding ticket per caller. Later replies in the same lane must wait.

In an exploratory breakdown of the 384 later replies on one CPU with all
due inputs saved together, the median time from arrival to save was 1.34 ms.
The median interval from save to receiver admission was 39.13 ms. Median
time from admission to service was 0.56 ms and service itself took 0.89 ms.
These medians come from separate distributions. They do not sum to a typical
individual trace. The long wait before admission merits a separate study of
which conversations can proceed independently without delaying older work.

## Read the comparison

The [plan](PLAN.md) fixes the arrival times, caller order and method rotation.
Each row pools eight trials of 216 replies. **Serial** commits each input
separately. **Batch** makes one transaction per pass with input. **All**
takes every currently due reply that fits. **Four** limits a pass to four
due replies. No path waits to assemble a group. Every method uses the same
fair [outbox](../../docs/correction-outbox.md) and receiver.

### Deadlines and delay

Saved and confirmed count replies within 20 ms of the intended arrival.
Later counts timely confirmations among the eight later replies per
follow-up wave, already included in the overall count. A dash means there
were no later arrivals. Times are milliseconds. Save and confirmation p99
are medians of the eight nearest-rank trial statistics. First is the median
of each trial's median time to admit the first member of each scheduled
wave. Worst is the slowest confirmation across all eight trials.

| CPUs | Profile | Method | Saved | Confirmed | Later | Save p99 | First | Confirm p99 | Worst |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Paced | Serial all | 1,728 | 1,706 | – | 2.68 | 2.08 | 16.85 | 32.10 |
| 1 | Paced | Batch all | 1,728 | 1,728 | – | 1.70 | 1.28 | 15.95 | 16.95 |
| 1 | Paced | Serial four | 1,728 | 1,728 | – | 2.51 | 2.06 | 16.91 | 18.28 |
| 1 | Paced | Batch four | 1,728 | 1,725 | – | 1.69 | 1.29 | 16.35 | 23.41 |
| 1 | Burst | Serial all | 1,728 | 0 | – | 17.27 | 16.74 | 61.13 | 63.63 |
| 1 | Burst | Batch all | 1,728 | 156 | – | 6.36 | 6.60 | 53.90 | 75.41 |
| 1 | Burst | Serial four | 1,454 | 98 | – | 26.84 | 7.07 | 52.17 | 62.55 |
| 1 | Burst | Batch four | 1,728 | 194 | – | 11.35 | 5.97 | 50.01 | 55.85 |
| 1 | Follow-up | Serial all | 1,728 | 9 | 0/384 | 14.90 | 26.60 | 58.15 | 63.66 |
| 1 | Follow-up | Batch all | 1,728 | 142 | 0/384 | 6.43 | 16.85 | 47.24 | 56.61 |
| 1 | Follow-up | Serial four | 1,642 | 99 | 0/384 | 21.40 | 18.44 | 47.44 | 55.51 |
| 1 | Follow-up | Batch four | 1,728 | 188 | 0/384 | 10.33 | 17.35 | 46.16 | 50.75 |
| 4 | Paced | Serial all | 1,728 | 1,728 | – | 2.49 | 2.28 | 16.51 | 17.74 |
| 4 | Paced | Batch all | 1,728 | 1,727 | – | 1.86 | 1.31 | 16.04 | 22.17 |
| 4 | Paced | Serial four | 1,728 | 1,728 | – | 2.47 | 2.29 | 16.29 | 17.69 |
| 4 | Paced | Batch four | 1,728 | 1,728 | – | 1.80 | 1.41 | 16.02 | 17.21 |
| 4 | Burst | Serial all | 1,709 | 0 | – | 19.32 | 18.14 | 59.19 | 77.13 |
| 4 | Burst | Batch all | 1,728 | 160 | – | 6.55 | 6.91 | 50.46 | 54.70 |
| 4 | Burst | Serial four | 1,413 | 94 | – | 28.31 | 7.40 | 50.69 | 59.12 |
| 4 | Burst | Batch four | 1,724 | 192 | – | 12.22 | 6.07 | 48.96 | 71.51 |
| 4 | Follow-up | Serial all | 1,728 | 3 | 0/384 | 16.54 | 27.01 | 54.78 | 57.20 |
| 4 | Follow-up | Batch all | 1,728 | 147 | 0/384 | 6.54 | 16.68 | 45.86 | 71.08 |
| 4 | Follow-up | Serial four | 1,577 | 110 | 0/384 | 23.51 | 17.76 | 44.52 | 47.72 |
| 4 | Follow-up | Batch four | 1,728 | 191 | 0/384 | 11.39 | 15.42 | 43.39 | 51.67 |

### Matched rounds

Count shuffles where the batch trial had a strictly lower p99 than the
serial trial with the same intake limit. The final column shows median
trial p99 save times in milliseconds on the four new burst shuffles alone.

| CPUs | Profile | Method | Saves faster | Confirmations faster | New burst shuffles, serial / batch |
| ---: | --- | --- | ---: | ---: | ---: |
| 1 | Paced | Batch all | 8/8 | 8/8 | – |
| 1 | Paced | Batch four | 7/8 | 6/8 | – |
| 1 | Burst | Batch all | 8/8 | 7/8 | 17.42 / 6.47 |
| 1 | Burst | Batch four | 8/8 | 7/8 | 26.69 / 11.46 |
| 1 | Follow-up | Batch all | 8/8 | 8/8 | – |
| 1 | Follow-up | Batch four | 8/8 | 7/8 | – |
| 4 | Paced | Batch all | 7/8 | 4/8 | – |
| 4 | Paced | Batch four | 8/8 | 6/8 | – |
| 4 | Burst | Batch all | 8/8 | 8/8 | 19.35 / 6.56 |
| 4 | Burst | Batch four | 8/8 | 5/8 | 28.60 / 12.22 |
| 4 | Follow-up | Batch all | 8/8 | 7/8 | – |
| 4 | Follow-up | Batch four | 8/8 | 7/8 | – |

### Storage and resources

Commits count successful intake transactions. Full counts passes with
overdue work and zero free space. Peak shows maximum outstanding work at
the sender and receiver including service. The two counts overlap. Files
is the combined size of both closed databases. Writes is the change in
Linux process `write_bytes` across dispatch and drain, including both
databases and their journals. CPU is process time. RSS is the fresh
process peak including setup, recorded before audit. File sizes, writes,
CPU and RSS are medians across trials. These counters cannot establish
energy use or physical drive wear.

| CPUs | Profile | Method | Commits | Full | Peak sender / receiver | Files KiB | Writes MiB | CPU ms | RSS MiB |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Paced | Serial all | 1,728 | 0 | 12 / 4 | 182.0 | 21.20 | 95.2 | 32.5 |
| 1 | Paced | Batch all | 432 | 0 | 8 / 4 | 182.0 | 17.03 | 90.8 | 32.7 |
| 1 | Paced | Serial four | 1,728 | 0 | 8 / 4 | 182.0 | 21.31 | 95.4 | 32.7 |
| 1 | Paced | Batch four | 432 | 0 | 8 / 4 | 182.0 | 17.13 | 93.2 | 32.6 |
| 1 | Burst | Serial all | 1,728 | 0 | 36 / 4 | 194.0 | 20.51 | 89.4 | 32.3 |
| 1 | Burst | Batch all | 48 | 0 | 36 / 4 | 194.0 | 14.74 | 85.0 | 32.5 |
| 1 | Burst | Serial four | 1,728 | 0 | 36 / 4 | 194.0 | 20.21 | 89.5 | 32.5 |
| 1 | Burst | Batch four | 432 | 0 | 36 / 4 | 194.0 | 16.08 | 85.4 | 32.4 |
| 1 | Follow-up | Serial all | 1,728 | 0 | 36 / 4 | 196.0 | 20.31 | 89.8 | 32.7 |
| 1 | Follow-up | Batch all | 64 | 0 | 36 / 4 | 194.0 | 14.63 | 86.1 | 32.9 |
| 1 | Follow-up | Serial four | 1,728 | 0 | 36 / 4 | 194.0 | 19.88 | 89.3 | 32.9 |
| 1 | Follow-up | Batch four | 432 | 0 | 36 / 4 | 194.0 | 15.93 | 85.4 | 32.8 |
| 4 | Paced | Serial all | 1,728 | 0 | 8 / 4 | 182.0 | 21.26 | 97.2 | 32.4 |
| 4 | Paced | Batch all | 432 | 0 | 8 / 4 | 182.0 | 16.85 | 97.1 | 32.6 |
| 4 | Paced | Serial four | 1,728 | 0 | 8 / 4 | 182.0 | 21.30 | 98.2 | 32.6 |
| 4 | Paced | Batch four | 432 | 0 | 8 / 4 | 182.0 | 16.85 | 95.7 | 32.5 |
| 4 | Burst | Serial all | 1,728 | 0 | 36 / 4 | 194.0 | 20.65 | 93.2 | 32.3 |
| 4 | Burst | Batch all | 48 | 0 | 36 / 4 | 194.0 | 14.94 | 90.7 | 32.4 |
| 4 | Burst | Serial four | 1,728 | 0 | 36 / 4 | 194.0 | 20.28 | 92.9 | 32.4 |
| 4 | Burst | Batch four | 432 | 0 | 36 / 4 | 194.0 | 16.32 | 92.7 | 32.3 |
| 4 | Follow-up | Serial all | 1,728 | 0 | 36 / 4 | 194.0 | 20.52 | 94.0 | 32.6 |
| 4 | Follow-up | Batch all | 64 | 0 | 36 / 4 | 196.0 | 14.77 | 90.6 | 32.8 |
| 4 | Follow-up | Serial four | 1,728 | 0 | 36 / 4 | 194.0 | 20.12 | 94.4 | 32.9 |
| 4 | Follow-up | Batch four | 432 | 0 | 36 / 4 | 194.0 | 16.07 | 91.3 | 32.7 |

### Caller fairness

Each caller had 432 arrivals per row. Low and gap are medians of the
fewest timely confirmations and the difference between best and worst
per caller within a 54-reply-per-caller trial. A zero gap can occur when
every caller misses every deadline.

| CPUs | Profile | Method | Atlas / Birch / Cedar / Delta on time | Low | Gap |
| ---: | --- | --- | ---: | ---: | ---: |
| 1 | Paced | Serial all | 427 / 426 / 426 / 427 | 54 | 0 |
| 1 | Paced | Batch all | 432 / 432 / 432 / 432 | 54 | 0 |
| 1 | Paced | Serial four | 432 / 432 / 432 / 432 | 54 | 0 |
| 1 | Paced | Batch four | 432 / 431 / 431 / 431 | 54 | 0 |
| 1 | Burst | Serial all | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Burst | Batch all | 43 / 37 / 40 / 36 | 4 | 2 |
| 1 | Burst | Serial four | 25 / 26 / 22 / 25 | 2 | 2 |
| 1 | Burst | Batch four | 50 / 47 / 48 / 49 | 4.5 | 2 |
| 1 | Follow-up | Serial all | 5 / 0 / 4 / 0 | 0 | 1 |
| 1 | Follow-up | Batch all | 36 / 34 / 35 / 37 | 3.5 | 1.5 |
| 1 | Follow-up | Serial four | 26 / 24 / 25 / 24 | 2 | 1 |
| 1 | Follow-up | Batch four | 52 / 45 / 45 / 46 | 4.5 | 2 |
| 4 | Paced | Serial all | 432 / 432 / 432 / 432 | 54 | 0 |
| 4 | Paced | Batch all | 432 / 431 / 432 / 432 | 54 | 0 |
| 4 | Paced | Serial four | 432 / 432 / 432 / 432 | 54 | 0 |
| 4 | Paced | Batch four | 432 / 432 / 432 / 432 | 54 | 0 |
| 4 | Burst | Serial all | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Burst | Batch all | 42 / 38 / 41 / 39 | 3.5 | 1.5 |
| 4 | Burst | Serial four | 25 / 22 / 22 / 25 | 2 | 2 |
| 4 | Burst | Batch four | 46 / 48 / 48 / 50 | 5 | 1 |
| 4 | Follow-up | Serial all | 1 / 0 / 2 / 0 | 0 | 0 |
| 4 | Follow-up | Batch all | 37 / 35 / 38 / 37 | 4 | 1.5 |
| 4 | Follow-up | Serial four | 29 / 27 / 28 / 26 | 2.5 | 1 |
| 4 | Follow-up | Batch four | 44 / 48 / 50 / 49 | 5 | 2 |

## Reproduce

Run these commands from the checkout. The first checks short traces without
scoring speed. The second runs 96 fresh processes in the current environment
and saves detailed timings outside the checkout.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_batch
python3 -m experiments.correction_batch --measure > ../batch-local.json
```

The [API](../../src/premisewire/correction_batch.py), [runner](runner.py),
[scorer](study.py), plan and previous study fingerprint were pinned before
measurement as `88fd83acee63712b1ae9202cdfb0ad5d5438cd6fcee88e1cd473d065faaaa8dd`.

Measurements on 27 December 2026 used Python 3.12.15 and SQLite 3.46.1 on
Linux arm64 in containers with one or four logical CPUs, a 512 MiB limit,
no swap or network, and a writable overlay filesystem. Both configurations
used the same Apple M5. Physical low-cost PCs, real customer workloads and
storage failures need separate validation. Eight repetitions cannot
establish a service guarantee.

The timing runs start with empty outboxes and drain normally. Separate
[API tests](../../tests/test_correction_batch.py) exercise full and invalid
groups and rollback. [Process interruption tests](../../tests/test_correction_batch_restart.py)
cover a partial insert, a committed group with a lost response, a permission
change and interruption during receipt removal. The [guide](../../docs/correction-batch.md)
explains when a host may safely retry.
