# When should a correction retry take a writer lock?

**Check for a committed reply first when recovering lost confirmations.** With four processes replaying saved actions, the median 99th percentile fell from 4.704 to 0.268 ms and throughput rose from 6,791 to 24,593 calls per second on one Apple M5. For a mix of new work and retries, the same extra read made the 99th percentile worse. Keep direct submission as the default.

## What the writer was doing

The [plan](PLAN.md) fixed 54 trials of 1,152 deliveries each. All paths received the same canonical JSON actions. Direct always acquires a writer reservation, even for a duplicate. [Read first](../../docs/correction-retry.md) can confirm a committed action under a read transaction. A miss requires another transaction. Single gives each of four processes one outstanding request to a dedicated writer over private pipes.

- **Fresh.** Each process handles its own 216 conversations. Neither alternative improved both planned measures. The single writer reduced the longest waits but increased the median p99 from 1.914 to 2.818 ms.
- **Shared.** Each process delivers the same 216 conversations in a different order. Three quarters of calls are duplicates. Only the single writer improved both measures. Its median p99 fell from 4.890 to 2.300 ms. Its per-run maximum improved in six of six paired rounds, while p99 improved in four. Its typical call took longer.
- **Replay.** The reviewer has already committed all actions. Both alternatives improved both measures in every paired round. Read first had the lowest p99 and highest throughput. Its median call still took 0.157 ms versus 0.131 ms for direct. Multiple callers can now verify saved replies concurrently.

## Response times

Times are milliseconds. Each row summarizes six runs. The first four timing columns are medians of per-run statistics. **Worst** is the slowest individual call across the six runs. The final two columns count all calls over each threshold out of 6,912. A single long wait can be invisible at the 99th percentile.

| Workload | Path | p50 | p95 | p99 | Median maximum | Worst | >10 ms | >100 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fresh | Direct | 0.363 | 0.497 | 1.914 | 382.616 | 400.716 | 51 | 19 |
| Fresh | Read first | 0.462 | 0.834 | 12.927 | 257.783 | 495.243 | 124 | 22 |
| Fresh | Single | 1.118 | 2.408 | 2.818 | 4.327 | 8.956 | 0 | 0 |
| Shared | Direct | 0.141 | 0.410 | 4.890 | 170.774 | 203.012 | 53 | 12 |
| Shared | Read first | 0.151 | 0.594 | 9.351 | 150.155 | 220.692 | 76 | 9 |
| Shared | Single | 0.610 | 1.799 | 2.300 | 3.636 | 5.236 | 0 | 0 |
| Replay | Direct | 0.131 | 0.178 | 4.704 | 100.699 | 136.626 | 57 | 3 |
| Replay | Read first | 0.157 | 0.198 | 0.268 | 0.738 | 0.881 | 0 | 0 |
| Replay | Single | 0.422 | 0.897 | 0.992 | 1.259 | 3.125 | 0 | 0 |

## Throughput and cost

These are also medians of six runs. CPU includes all four clients and the active writer loop where applicable. The main database contains the same logical decisions for each method within a workload. File allocation can vary with insertion order.

| Workload | Path | Calls/s | CPU µs/call | Database bytes |
| --- | --- | ---: | ---: | ---: |
| Fresh | Direct | 2,309 | 331.9 | 610,304 |
| Fresh | Read first | 1,977 | 427.7 | 608,256 |
| Fresh | Single | 2,584 | 355.8 | 610,304 |
| Shared | Direct | 4,806 | 182.6 | 167,936 |
| Shared | Read first | 5,141 | 217.0 | 167,936 |
| Shared | Single | 4,968 | 208.4 | 172,032 |
| Replay | Direct | 6,791 | 135.7 | 169,984 |
| Replay | Read first | 24,593 | 160.7 | 169,984 |
| Replay | Single | 6,983 | 161.2 | 169,984 |

## Correctness

All 62,208 timed deliveries returned the intended conversation, stage and sequence. Each fresh run recorded 864 decisions and 288 expansions. Each shared run recorded 216 decisions and 72 expansions and recognized 864 duplicates. Each replay run returned 1,152 duplicate acknowledgements and preserved the original 216 rows. Delayed Show all receipts never returned a final decision number.

After reopening, the underlying queue paths verified 31,104 duplicate acknowledgements and refused 93,312 stale attempts across the trials. These checks used a revoked grant, a renewed grant and a corrected journal. All database integrity and foreign key checks passed. Separate tests cover a changed grant and a crossed answer through the writer's private pipe, plus competing writes between a read miss and writer acquisition.

## Limits and reproduction

Python 3.12.13, SQLite 3.53.4, Apple M5. The synthetic workload used local storage, scripted choices, in-memory permission lookups and clients that wait for a reply before sending the next message. The single writer already knows each client's intended sequence. A real host must independently authenticate every action. The measurements exclude process startup, registration and network transport. They cannot predict performance under an unbounded backlog, on a low-end PC or with a remote grant service. They do not measure model quality.

Run from the checkout with Python 3.11 or newer. The short replay exercises each combination on nine conversations per worker. The full comparison saves individual durations in nanoseconds. Timing and file sizes vary by machine.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_contention
python3 -m experiments.correction_contention --measure > ../contention.json
python3 -m unittest discover -s tests -p 'test_correction_retry*.py'
python3 -m unittest discover -s tests -p 'test_correction_contention.py'
```

The plan, inputs, code and prior frame study fingerprint were frozen locally on 27 December 2026 before measurement. The fingerprint was `2ed711ec185e74d2ee3a2cdac4004ca4220fcd424defccca4124a291e0655d01`. An independent standard-library calculation over the individual samples reproduced every summary value. The [workload](workload.py), [runner](runner.py) and [scorer](study.py) are published together with the findings.
