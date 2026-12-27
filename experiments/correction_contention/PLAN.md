# How long does a correction wait when four workers share one database?

27 December 2026. Freeze this plan, the three execution paths, workload, scoring code and [previous comparison](../correction_frames/PLAN.md) fingerprint locally before collecting timings. Publish the plan and findings together. This is a comparison of local scheduling strategies using fictional actions with in-memory grants.

## Fixed workload

Reuse the 216 conversations from 24 histories, three paths and three identifier lengths in the frame study. Each worker submits all 288 canonical JSON envelopes once, with Show all immediately before its expanded choice. Shuffle whole conversations independently per worker with Python Random seeded by 790000 + 10 times the one-based round + the zero-based worker index. Replace the first letter of the conversation ID. Preserve all message lengths.

| Workload | Prefix per worker | State before timing | Expected new decisions | Expansions | Duplicates |
| --- | --- | --- | ---: | ---: | ---: |
| Fresh | a, b, c, d | Registered | 864 | 288 | 0 |
| Shared | a, a, a, a | Registered | 216 | 72 | 864 |
| Replay | a, a, a, a | Already committed | 0 | 0 | 1,152 |

Each trial uses a fresh temporary SQLite file. Register every unique opening before timing. For replay, commit the full sequence for every conversation through the direct path first. Retain the same SQLite schema, default journal mode and FULL synchronous setting throughout.

## Contenders

1. **Direct** uses four independent processes calling the existing queue. Each submission enters a writer transaction.
2. **Read first** uses four independent processes. A read transaction can acknowledge an existing expansion or final decision only after checking the original action, retained state, live grant and journal. On a miss, close the snapshot and enter the original writer path with all checks.
3. **Single** uses four producers and one local writer process. Each producer has one private pipe and waits for a receipt before its next send. This bounds outstanding requests at four. The writer reads one packet per ready connection per pass and uses its independently prepared action for that worker and index. The writer calls the direct path. Include the packet transfer and JSON receipt in response time. The script supplies the trusted host context. It does not simulate authenticating remote callers.

For each of six rounds use the next permutation of direct, read first and single in that order. Run each workload with that order and rotate which workload starts the round, beginning with fresh. Complete all 54 trials. Use the same shuffled order within each paired comparison. No discarded warm-ups. The short regression run uses only the first nine flows and first round. It produces no speed estimates.

## Scoring

Time each individual synchronous call from just before submission through receipt, including waits. Each worker has one outstanding call. This closed workload can measure stalls but cannot predict how a growing backlog will behave. Exclude startup, registration, fixture construction, post-run inspection and report transfer. Measure wall time from earliest start through latest finish across the four workers. Sum process CPU time inside their loops plus the writer service loop for single. Record final main database file bytes before inspection.

For each run report nearest-rank p50, p95 and p99, maximum, counts strictly above 10 and 100 ms, calls per second and CPU per call. Keep every individual duration locally. Use the median of the six per-run metrics for each pairing, also reporting the worst single wait and total counts above each threshold. Treat maximum wait and throughput as separate outcomes. Favor a path for a workload only if it lowers both median p99 and median maximum relative to direct. Disclose throughput, CPU and storage costs even if a path qualifies. No default change or latency guarantee follows from a single machine.

Reject any invalid run. Require the exact durable decisions, contiguous sequences, intended conversation, stage and sequence in every receipt and one winner per fresh action. Replays have no winners. Reopen the file and retry every unique action including delayed Show all. Require the original acknowledgement, plus refusal after revocation, renewal or a journal correction. Re-read all decisions and run SQLite integrity and foreign key checks. Test cross-routed replies, permission changes during handoff and conflicting commits separately, outside latency measurements.
