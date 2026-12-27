# What did it cost to confirm every correction?

In **96 trials**, the reviewer confirmed all **20,736** scheduled replies.
After reopening each review database, resending all 216 replies returned their
original sequences without an extra decision. The audit also matched every
choice, stage and conversation. These are repeated synthetic trials over 216
distinct cases. They measure delivery. The intended claims are supplied in advance.

## Main findings

- **Paced traffic.** Immediate retry met the 20 ms target for 1,728 of 1,728
  arrivals across the two CPU settings. No paced offer actually needed a retry.
  Backoff missed one deadline. Direct submission met 1,188 of 1,728.
- **Bursts.** Fair scheduling kept the receiver at four unfinished replies or
  fewer and caused zero extra offers. Immediate retry added 763 offers and
  backoff added 755. All three durable senders missed the target for all 5,184
  burst replies. Direct submission met it for 358 of 1,728.
- **New arrivals during a backlog.** None of the 1,152 later replies across
  the three sender policies met the deadline. The direct reference confirmed
  96 of its 384 later arrivals on time.
- **Slow tail.** Both burst comparisons favored the durable senders on
  median trial p99. For example, on one CPU the fair sender's median p99 was
  67.96 ms against 81.22 ms for direct. The fair sender also used about 90 ms
  of CPU per trial against 62 ms for direct. Reducing tail delay cost CPU here.

## Where the time went

The host saved all due replies one at a time before calling `pump`. In an
exploratory breakdown of the first action of each of 24 full bursts, the
median delay until the first receiver admission with fair scheduling was
**20.76 ms** on one CPU and **19.41 ms** on four. On one CPU, 13 of 24 waves
had already missed the deadline at first admission. The first grant check
then included a deliberate 8 ms delay. Vary the number of saves per pass
before tuning retry intervals.

The first one-CPU paced trial with fair scheduling had a 155.24 ms first
service and a 154.69 ms gap between the fourth and fifth saved arrivals.
These intervals overlap. Only 44 of 216 met the deadline, and all 29
full-outbox deferrals occurred in this trial. Each of the next three trials
met all 216 deadlines. The measurements cannot isolate the cause of that
pause. We kept the trial and include both totals and extremes below.

## Coverage within 20 ms

Each row pools four trials of 216. First try and retried are on-time counts
over all actions in each group. Extra offers count every busy response,
including repeated refusals of the same action. Later arrivals are the
last eight actions in each follow-up wave, a subset of the first two groups.
A dash means the group was empty.

| CPUs | Profile | Method | On time | Late | First try | Retried | Extra offers | Later arrivals |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Paced | Direct | 532 | 332 | 532/864 | – | 0 | – |
| 1 | Paced | Immediate | 864 | 0 | 864/864 | – | 0 | – |
| 1 | Paced | Backoff | 863 | 1 | 863/864 | – | 0 | – |
| 1 | Paced | Fair | 692 | 172 | 692/864 | – | 0 | – |
| 1 | Burst | Direct | 149 | 715 | 149/864 | – | 0 | – |
| 1 | Burst | Immediate | 0 | 864 | 0/608 | 0/256 | 377 | – |
| 1 | Burst | Backoff | 0 | 864 | 0/589 | 0/275 | 374 | – |
| 1 | Burst | Fair | 0 | 864 | 0/864 | – | 0 | – |
| 1 | Follow-up | Direct | 163 | 701 | 163/864 | – | 0 | 40/192 |
| 1 | Follow-up | Immediate | 0 | 864 | 0/648 | 0/216 | 312 | 0/192 |
| 1 | Follow-up | Backoff | 0 | 864 | 0/616 | 0/248 | 325 | 0/192 |
| 1 | Follow-up | Fair | 2 | 862 | 2/864 | – | 0 | 0/192 |
| 4 | Paced | Direct | 656 | 208 | 656/864 | – | 0 | – |
| 4 | Paced | Immediate | 864 | 0 | 864/864 | – | 0 | – |
| 4 | Paced | Backoff | 864 | 0 | 864/864 | – | 0 | – |
| 4 | Paced | Fair | 863 | 1 | 863/864 | – | 0 | – |
| 4 | Burst | Direct | 209 | 655 | 209/864 | – | 0 | – |
| 4 | Burst | Immediate | 0 | 864 | 0/609 | 0/255 | 386 | – |
| 4 | Burst | Backoff | 0 | 864 | 0/612 | 0/252 | 381 | – |
| 4 | Burst | Fair | 0 | 864 | 0/864 | – | 0 | – |
| 4 | Follow-up | Direct | 240 | 624 | 240/864 | – | 0 | 56/192 |
| 4 | Follow-up | Immediate | 0 | 864 | 0/597 | 0/267 | 351 | 0/192 |
| 4 | Follow-up | Backoff | 0 | 864 | 0/620 | 0/244 | 320 | 0/192 |
| 4 | Follow-up | Fair | 0 | 864 | 0/864 | – | 0 | 0/192 |

## Delay and resources

Times are milliseconds from intended arrival. P99 is the median of four
nearest-rank trial p99 values. Worst is the maximum across the trials.
Sender peak counts saved replies awaiting host confirmation. Receiver peak
includes work in service and uses executor backlog for direct. These counts
overlap. Full counts enqueue deferrals until a later pass. CPU is median
process time per trial through drain. RSS is median peak resident memory in
MiB for the fresh process including setup, sampled before the recovery audit.

| CPUs | Profile | Method | P99 | Worst | Sender peak | Receiver peak | Full | CPU ms | RSS MiB |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Paced | Direct | 109.22 | 185.67 | – | 24 | 0 | 72.2 | 31.0 |
| 1 | Paced | Immediate | 16.92 | 19.59 | 8 | 7 | 0 | 94.1 | 30.5 |
| 1 | Paced | Backoff | 17.31 | 20.07 | 8 | 7 | 0 | 94.9 | 30.4 |
| 1 | Paced | Fair | 17.20 | 207.44 | 64 | 4 | 29 | 93.3 | 30.6 |
| 1 | Burst | Direct | 81.22 | 159.45 | – | 45 | 0 | 62.2 | 31.2 |
| 1 | Burst | Immediate | 65.90 | 109.69 | 38 | 16 | 0 | 91.8 | 30.6 |
| 1 | Burst | Backoff | 67.52 | 71.71 | 36 | 16 | 0 | 92.5 | 30.5 |
| 1 | Burst | Fair | 67.96 | 69.63 | 36 | 4 | 0 | 89.7 | 30.5 |
| 1 | Follow-up | Direct | 75.17 | 97.63 | – | 41 | 0 | 63.4 | 30.9 |
| 1 | Follow-up | Immediate | 64.93 | 81.49 | 36 | 16 | 0 | 93.0 | 30.2 |
| 1 | Follow-up | Backoff | 65.80 | 71.99 | 36 | 16 | 0 | 96.3 | 30.1 |
| 1 | Follow-up | Fair | 62.42 | 68.53 | 36 | 4 | 0 | 95.3 | 30.2 |
| 4 | Paced | Direct | 57.55 | 107.44 | – | 17 | 0 | 96.4 | 30.9 |
| 4 | Paced | Immediate | 15.74 | 18.34 | 8 | 8 | 0 | 96.2 | 30.4 |
| 4 | Paced | Backoff | 15.71 | 19.06 | 8 | 8 | 0 | 96.2 | 30.3 |
| 4 | Paced | Fair | 16.81 | 20.38 | 8 | 4 | 0 | 98.4 | 30.5 |
| 4 | Burst | Direct | 77.02 | 90.07 | – | 36 | 0 | 68.3 | 31.1 |
| 4 | Burst | Immediate | 59.36 | 63.15 | 36 | 16 | 0 | 93.1 | 30.5 |
| 4 | Burst | Backoff | 61.35 | 63.36 | 36 | 16 | 0 | 93.9 | 30.4 |
| 4 | Burst | Fair | 63.53 | 66.72 | 36 | 4 | 0 | 97.7 | 30.4 |
| 4 | Follow-up | Direct | 86.14 | 257.11 | – | 36 | 0 | 70.9 | 30.9 |
| 4 | Follow-up | Immediate | 56.94 | 76.29 | 36 | 16 | 0 | 103.4 | 30.2 |
| 4 | Follow-up | Backoff | 57.51 | 63.57 | 36 | 16 | 0 | 94.3 | 30.1 |
| 4 | Follow-up | Fair | 60.23 | 63.79 | 36 | 4 | 0 | 94.3 | 30.2 |

## Per-caller results

Each caller scheduled 216 actions per row across four trials. Low and gap
are medians of the fewest on time and the difference between most and fewest
on time within a single 54-action-per-caller trial. A zero gap can mean every
caller missed every deadline.

| CPUs | Profile | Method | Atlas / Birch / Cedar / Delta on time | Low | Gap |
| ---: | --- | --- | ---: | ---: | ---: |
| 1 | Paced | Direct | 131 / 132 / 132 / 137 | 30 | 6 |
| 1 | Paced | Immediate | 216 / 216 / 216 / 216 | 54 | 0 |
| 1 | Paced | Backoff | 215 / 216 / 216 / 216 | 54 | 0 |
| 1 | Paced | Fair | 173 / 173 / 173 / 173 | 54 | 0 |
| 1 | Burst | Direct | 53 / 11 / 45 / 40 | 2 | 17 |
| 1 | Burst | Immediate | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Burst | Backoff | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Burst | Fair | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Follow-up | Direct | 46 / 31 / 41 / 45 | 7.5 | 8 |
| 1 | Follow-up | Immediate | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Follow-up | Backoff | 0 / 0 / 0 / 0 | 0 | 0 |
| 1 | Follow-up | Fair | 1 / 0 / 1 / 0 | 0 | 0.5 |
| 4 | Paced | Direct | 172 / 167 / 156 / 161 | 37.5 | 7.5 |
| 4 | Paced | Immediate | 216 / 216 / 216 / 216 | 54 | 0 |
| 4 | Paced | Backoff | 216 / 216 / 216 / 216 | 54 | 0 |
| 4 | Paced | Fair | 216 / 216 / 216 / 215 | 54 | 0 |
| 4 | Burst | Direct | 47 / 42 / 99 / 21 | 4.5 | 21 |
| 4 | Burst | Immediate | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Burst | Backoff | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Burst | Fair | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Follow-up | Direct | 66 / 49 / 39 / 86 | 9 | 13.5 |
| 4 | Follow-up | Immediate | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Follow-up | Backoff | 0 / 0 / 0 / 0 | 0 | 0 |
| 4 | Follow-up | Fair | 0 / 0 / 0 / 0 | 0 | 0 |

## Reproduce

Run from a source checkout with Python 3.11 or later. The first command
checks 12 replies per combination without scoring speed. The second captures
48 full trials for one environment. Store measurements outside the checkout.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_outbox
python3 -m experiments.correction_outbox --measure > ../outbox-local.json
```

The [plan](PLAN.md) and [scoring code](study.py) were frozen with the
[sender](../../src/premisewire/correction_outbox.py), [runner](runner.py)
and [previous study](../correction_backlog/RESULTS.md) fingerprint before
measurement. The resulting identifier was
`d0c5f1ff6591d6d83577da3e21471996585aba38fe84c13f40133ba37d89d7e7`.

These trials used Python 3.12.15 and SQLite 3.46.1 on 27 December 2026,
in Linux arm64 containers with one or four logical CPUs, a 512 MiB memory
limit, swap and network disabled and a writable overlay filesystem. Both
settings shared one Apple M5 host. Scheduling and storage delays vary.
There are only four repetitions per setting. Physical budget PCs, genuine
user arrival patterns, network transport and slow external identity systems
remain untested.

Direct submission uses unbounded volatile executors and measures the worker
return from the database call. Durable sending includes the local outbox,
independent authorization on every attempt, the receiver and the collecting
pass. This comparison covers whole delivery paths. It cannot assign every
difference to the scheduling policy. Four callers with one fair ticket each
cannot fill 16 empty slots. Competing senders may still encounter busy
responses.

[Separate restart tests](../../tests/test_correction_outbox_restart.py)
terminate real processes around admission and commit. They check lost
receipts, a revoked retry and fresh work after a refusal. The timing trials
use a clean drain before their recovery audit. See the [integration guide](../../docs/correction-outbox.md)
for the difference between a busy reply and an unknown outcome.
