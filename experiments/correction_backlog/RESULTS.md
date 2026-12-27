# What happens when a reviewer cannot keep up?

**The [live receiver](../../docs/correction-receiver.md) kept up with paced traffic on one logical CPU. Bursts still need a retry strategy.** It confirmed all 1,296 paced offers within 20 ms. When 36 replies arrived together, its 16 slots filled and 720 of 1,296 offers needed another attempt. Direct submission confirmed more burst replies within the target on both CPU settings. The receiver spread the timely confirmations more evenly among callers.

## Count every offer

The [plan](PLAN.md) scheduled 216 distinct final replies per trial. Paced traffic sent four together every 10 ms. Bursts sent 36 together every 90 ms. Each profile delayed six grant checks by 8 ms apiece. The producer kept the original timeline even while the reviewer was busy. Each row totals six trials. The 20 ms deadline is a research target.

- **Direct** had four threads, one per caller, resolving each action at service time.
- **Scripted** had one FIFO writer with an advance copy of each intended action. Both references accepted the whole trace.
- **Receiver** had one writer, 16 slots and a limit of four per caller. It served callers in rotation and looked up the current action using an independent caller and key. All three paths rechecked grants inside SQLite transactions.

| Logical CPUs | Arrival | Method | Within 20 ms | Late | Busy | Within target |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | Paced | Direct | 841 | 455 | 0 | 64.9% |
| 1 | Paced | Scripted | 1,296 | 0 | 0 | 100.0% |
| 1 | Paced | Receiver | 1,296 | 0 | 0 | 100.0% |
| 1 | Burst | Direct | 202 | 1,094 | 0 | 15.6% |
| 1 | Burst | Scripted | 103 | 1,193 | 0 | 7.9% |
| 1 | Burst | Receiver | 105 | 471 | 720 | 8.1% |
| 4 | Paced | Direct | 914 | 382 | 0 | 70.5% |
| 4 | Paced | Scripted | 1,294 | 2 | 0 | 99.8% |
| 4 | Paced | Receiver | 1,296 | 0 | 0 | 100.0% |
| 4 | Burst | Direct | 335 | 961 | 0 | 25.8% |
| 4 | Burst | Scripted | 153 | 1,143 | 0 | 11.8% |
| 4 | Burst | Receiver | 216 | 360 | 720 | 16.7% |

An offer that got a busy signal never entered the queue. Busy counts as a missed deadline. The single CPU burst result illustrates why response time alone can mislead. The receiver had the shortest maximum wait among admitted calls, yet direct submission completed 202 offers on time compared with 105 for the receiver.

## Where the time went

Wait runs from intended arrival until service starts. Response runs from intended arrival through verified completion. These times cover admitted calls only. P99 uses the nearest rank within each trial. The table reports medians of p99, CPU time per trial and peak process resident memory. Worst response and peak unfinished work are the extremes over six trials.

| CPUs | Arrival | Method | Wait p99 ms | Response p99 ms | Worst ms | Peak unfinished | CPU ms | Peak MiB |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Paced | Direct | 98.80 | 108.80 | 385.71 | 38 | 75.3 | 31.1 |
| 1 | Paced | Scripted | 14.58 | 15.66 | 17.27 | 8 | 62.4 | 30.0 |
| 1 | Paced | Receiver | 14.05 | 15.09 | 17.12 | 8 | 63.2 | 29.9 |
| 1 | Burst | Direct | 87.73 | 88.70 | 110.38 | 45 | 59.2 | 31.1 |
| 1 | Burst | Scripted | 51.91 | 52.61 | 62.61 | 36 | 54.9 | 30.0 |
| 1 | Burst | Receiver | 41.05 | 42.13 | 43.95 | 16 | 33.2 | 29.9 |
| 4 | Paced | Direct | 98.29 | 108.28 | 236.51 | 30 | 80.9 | 30.9 |
| 4 | Paced | Scripted | 16.79 | 17.49 | 21.42 | 8 | 55.7 | 29.9 |
| 4 | Paced | Receiver | 16.40 | 17.32 | 19.69 | 8 | 58.6 | 29.7 |
| 4 | Burst | Direct | 93.57 | 94.28 | 141.17 | 45 | 59.6 | 31.0 |
| 4 | Burst | Scripted | 53.83 | 54.60 | 74.02 | 36 | 56.0 | 30.0 |
| 4 | Burst | Receiver | 34.09 | 34.71 | 43.05 | 16 | 28.7 | 29.7 |

Peak unfinished work includes active service. The receiver did less first-pass work during bursts. Its CPU figure excludes subsequently retrying busy offers. Peak memory includes the interpreter, synthetic fixtures and retained results. These measurements cannot establish the memory footprint of a complete assistant.

## Did all four callers get a turn?

The four counts are timely confirmations for Atlas, Birch, Cedar and Delta, each out of 324 offers. The last columns show the median lowest timely count and median difference between the best and worst caller within a trial. Each caller offered 54 replies per trial. Each had nine slow checks across six trials.

| CPUs | Arrival | Method | Timely by caller | Lowest of 54 | Gap |
| ---: | --- | --- | --- | ---: | ---: |
| 1 | Paced | Direct | 222 / 184 / 207 / 228 | 28.5 | 14.5 |
| 1 | Paced | Scripted | 324 / 324 / 324 / 324 | 54 | 0 |
| 1 | Paced | Receiver | 324 / 324 / 324 / 324 | 54 | 0 |
| 1 | Burst | Direct | 58 / 19 / 50 / 75 | 2.5 | 12.5 |
| 1 | Burst | Scripted | 27 / 21 / 27 / 28 | 0 | 9 |
| 1 | Burst | Receiver | 26 / 26 / 27 / 26 | 4 | 1 |
| 4 | Paced | Direct | 211 / 243 / 216 / 244 | 31.5 | 10 |
| 4 | Paced | Scripted | 324 / 323 / 323 / 324 | 54 | 0 |
| 4 | Paced | Receiver | 324 / 324 / 324 / 324 | 54 | 0 |
| 4 | Burst | Direct | 75 / 85 / 89 / 86 | 5.5 | 17 |
| 4 | Burst | Scripted | 43 / 34 / 40 / 36 | 1 | 11 |
| 4 | Burst | Receiver | 56 / 54 / 52 / 54 | 8.5 | 2 |

Per-caller limits and round-robin service kept the difference small in this trace. A slow synchronous grant check can still delay everyone sharing a writer. The scripted and live writers performed similarly on paced arrivals. This experiment compares complete policies, so it cannot isolate the contribution of a single scheduling choice.

## Recovery

Across 72 trials, the first pass recorded 14,112 decisions and explicitly deferred 1,440. All accepted replies matched the intended conversation, selection and stage in caller order. After reopening, the host resubmitted every offer serially through the durable queue, including those whose confirmation it simulated losing. Every repeat recovered the original sequence. The 1,440 busy offers received their first entries. Every trial ended with exactly 216 distinct decisions and passed database integrity checks. This recovery pass requires the caller to retain its packet and authorization.

Separate [process tests](../../tests/test_correction_receiver_process.py) stopped a worker between commit and acknowledgement with a second ticket waiting. On restart, the committed decision returned its original sequence. The pending one needed a new submission. Further [receiver tests](../../tests/test_correction_receiver.py) check rollback, changed journals and grants, delayed expansion, abandoned receipts and shutdown.

## Reproduce

The measurements used Linux arm64 containers on one Apple M5, Python 3.12.15 and SQLite 3.46.1. Each had 512 MiB of memory, swap disabled, networking disabled and a writable overlay filesystem. CPU affinity was restricted to logical CPU 0 or CPUs 0 through 3. Each timing trial used a fresh process. The workloads use synthetic messages, a local permission source and one simulated delay. They provide no physical low-end PC performance guarantee.

From the checkout, run the short recovery check or collect the full 36 trials in each chosen environment. The full output includes raw local timing offsets, CPU affinity and per-method summaries.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_backlog
python3 -m experiments.correction_backlog --measure > ../backlog.json
python3 -m unittest discover -s tests -p 'test_correction_receiver*.py'
python3 -m unittest discover -s tests -p 'test_correction_backlog.py'
```

The [trace](trace.py), [runner](runner.py), [scorer](study.py), plan, receiver and prior study fingerprint were frozen locally on 27 December 2026 before measurement. The fingerprint was `c3f4f51c4b352ce7a0d5f541c63fe51a0b690ceca4c9eae416691c090e1bc48e`. A separate calculation from the individual arrival and completion records reproduced every summary value. The plan and results are published together.
