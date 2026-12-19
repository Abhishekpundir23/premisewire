# What does a reviewer miss while offline?

The release answer can change and return to the same value while a reviewer is away. Comparing only the two ends missed **120 of 486 required reviews**. Full replay, processing every approval when it arrived and [catching up in one transaction](../../docs/catchup.md) found all 486.

The advantage over separate ledger updates is a single verified transition on disk. In 144 attempts with missing decisions, 144 reordered histories and 144 interrupted permission checks, the original SQLite row stayed intact. Repeating the 144 valid deliveries reproduced the current queue without a second update.

## Which notes should be open on return?

Each of 72 synthetic histories supplies two independent windows. Enroll at step 1, then return at step 4 or step 5. Each step is a decision on an approved policy and a feed revision. Use versions v1, v1, v2, v3 and v1 in order. The initial passing feed grows at step 2. Steps 3–5 reuse that evidence. Version 3 considers only the latest attempt for the release question.

There are four notes per window. A note needs review if any answer it tracks changed at least once since enrollment. There are no acknowledgments in these windows. Count a note once on return, even if it changed several times. This differs from [counting each inspection](../ledger/RESULTS.md). Repeated windows share the same histories. These checks cannot establish the frequency of missed work in a deployment.

| Return | Checks | Required | Found by endpoint comparison | Missed | Found by each full method |
| --- | ---: | ---: | ---: | ---: | ---: |
| Step 4 | 288 | 243 | 171 | 72 | 243 |
| Step 5 | 288 | 243 | 195 | 48 | 243 |
| Combined | 576 | 486 | 366 | 120 | 486 |

No method added an unnecessary review. Of the 366 notes the endpoint comparison correctly flagged, 108 had changed more than once. The expected changes come from scanning every transition in the labeled answers and checking those labels against raw jobs. The verified paths must produce identical tickets, reports and stored rows. The in-memory replay must match every substantive change in the expected summaries.

## Recovery cost

Local medians in milliseconds for three additional sweeps of 144 recoveries on an Apple M5 with Python 3.12.13. We rotate method order and exclude preparing inputs, enrolling, fault probes, checking results, measuring storage and network time.

| Method | Missed | Extra | CPU ms | Wall ms |
| --- | ---: | ---: | ---: | ---: |
| Compare endpoints in memory | 120 | 0 | 2.176000 | 2.255666 |
| Replay trusted jobs and rule versions in memory | 0 | 0 | 3.556000 | 3.635500 |
| Verify and commit each approval separately | 0 | 0 | 486.799000 | 501.163453 |
| Verify all and commit once | 0 | 0 | 159.551000 | 165.021951 |

In-memory methods trust the job log, policy catalog and revision boundaries. They do not check receipts, persist the result or enforce changing authorization. Use trusted replay if that already covers the workflow. Sequential verification models processing each decision while its approval was live. Historical grants cannot be replayed to authorize a returning reviewer. Catch-up uses one live grant covering the whole window and checks it repeatedly.

| Verified path | Full feed bytes | Stamp bytes | Host metadata bytes | Retained logical bytes |
| --- | ---: | ---: | ---: | ---: |
| Separate updates | 1,750,735 | 16,128 | 471,744 | 156,198 |
| One transaction | 500,210 | 16,128 | 290,232 | 156,198 |

A full feed per invocation plus raw stamps totals 1,766,863 bytes versus 516,338. This counts canonical serialized inputs once per operation. Host metadata is counted separately, even when a host rereads it many times. Retained bytes count row keys, body and checksum. The figures exclude shared tables, SQLite page overhead, enrollment, framing and any compression. A receiver caching identical feeds could remove the entire feed transfer difference in this particular comparison.

## When evidence grows

We also ran a controlled scaling test. One job always passes and a second alternates failure and success. The policy stays at v1. For each width, both histories start with one passing attempt and end with the same feed. In the shared condition, every delivery sees the final evidence. In the growing condition, every delivery sees one more attempt. At 32 decisions the release summary changes once in the shared condition and 32 times in the growing one. Within each condition, the two verified paths matched on answers, change history, tickets and retained state.

| Decisions | Evidence | Separate full feeds | Separate cached feeds | Separate deltas | One full feed | One delta | Separate ms | Together ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | shared | 5,772 | 2,886 | 2,056 | 2,886 | 2,056 | 1.870583 | 0.987208 |
| 2 | growing | 4,856 | 4,856 | 2,286 | 2,886 | 2,056 | 1.684208 | 0.964042 |
| 8 | shared | 66,912 | 8,364 | 7,534 | 8,364 | 7,534 | 14.669916 | 2.308958 |
| 8 | growing | 41,336 | 41,336 | 9,144 | 8,364 | 7,534 | 10.543833 | 2.385750 |
| 16 | shared | 250,816 | 15,676 | 14,846 | 15,676 | 14,846 | 48.686208 | 4.457291 |
| 16 | growing | 141,140 | 141,140 | 18,303 | 15,676 | 14,846 | 30.802292 | 4.584125 |
| 32 | shared | 969,600 | 30,300 | 29,470 | 30,300 | 29,470 | 175.485542 | 9.756542 |
| 32 | growing | 516,236 | 516,236 | 36,623 | 30,300 | 29,470 | 101.356583 | 10.250334 |

Byte columns cover evidence only. Cached transfers skip identical digests. The [delta reader](../../src/premisewire/observer.py) starts with an acknowledged local baseline and verifies every reconstructed feed before using it. Both paths also require a 32-byte stamp per decision and independent authority. The timed operations use complete feeds in memory. Wall times are medians of three more runs per window with alternating method order. They exclude delta creation, restoration, transport and enrollment.

At 32 decisions with growing evidence, deltas reduce the transfer difference to 36,623 versus 29,470 bytes. With identical repeated evidence, cached delivery or deltas use the same evidence bytes either way. The raw repeated-feed comparison overstates savings for a service that already caches data. These eight windows use a single designed timeline and small policies. They show how costs change on that timeline. A throughput estimate needs a representative workload.

## Interrupted operations

The [recovery replay](recovery.py) uses five ordinary Node.js stamps with a Python SQLite receiver. The first window runs from step 1 to 4, the second from step 2 to 5 with a citation already acknowledged. Evidence first records a failure and then a recovery. In each window the worker exits immediately before commit or immediately after it. The saved row must match the exact starting or final state respectively. On retry, each of four withdrawals yields only a denial. Under restored access, recovery advances a missing write or recognizes a completed one. Four expired acknowledgments fail. Redelivery preserves the current acknowledgment.

Separate [receiver tests](../../tests/test_catchup.py) cover a competing acknowledgment, overlapping workers, every grant check, altered receipts and forked histories. Process interruption on one local disk cannot establish behavior under power loss, compromised files, multi-host writes or a host that invents its own history.

## Reproduce

From the checkout use Python 3.11–3.14. The process recovery command also uses Node.js 22 or 26. The fixtures use pinned example decision tables.

```sh
export PYTHONPATH=src
python3 -m experiments.catchup --details
python3 -m experiments.catchup --measure
python3 -m experiments.catchup.growth
python3 -m experiments.catchup.growth --measure
python3 -m experiments.catchup.recovery
```

The detailed study including its newline has SHA-256 `c30a0c2dbfb76b02a690e3af9f2569a17c912d7a63d5acfbe1ef3962c837d3e3`. The untimed growth replay has SHA-256 `0a169e076f93a401aa2d1fcdd5bbde0081966d30ef13864bfc68f19fe6017da6`.
