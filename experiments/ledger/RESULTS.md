# Do pending reviews survive a reversal?

A single comparison can miss a change that a reviewer never saw. Across 72 synthetic release histories, checking the current answers against the last reviewed ones missed **120 of 792 required appearances**. Reconstructing the entire sequence, a small application using SQLite and the [review ledger](../../docs/review-ledger.md) each found all 792. The small application took about a quarter of the ledger's time with both writing to disk.

## What counts

A note is due whenever **any** of its selected answers changed in an approved decision since the last acknowledgment. A return to the starting answer still counts. A new policy with identical answers does not create work. This definition suits teams that want to investigate intervening changes. A team interested only in today's answer can reasonably choose a cheaper comparison.

Each held-out history has four overlapping notes. The five approved decisions are a passing opening, an updated job feed, and three policy changes on that same updated feed. The policies in order are v1, v1, v2, v3 and v1. Version 3 changes just the release question to consider the latest attempt. Each step after enrollment contributes four checks before any acknowledgment. At step three, acknowledge the citation if pending (66 histories). Expected summaries come from scanning the individual labeled answer transitions since each note was last reviewed. The experiment also checks the labels against a direct lookup over the job records.

The denominator is 72 × 4 updates × 4 notes = 1,152 checks. A note may count several times. The same 72 histories contribute to each method. Repeated checks are dependent. No human decisions, time saved or customer incidents were measured.

| Method | Found | Missed | Distinct history and note pairs missed at least once | Unnecessary | Logical bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compare with previous step | 423 | 369 | 243 | 0 | 2,808 |
| Compare with last acknowledgment | 672 | 120 | 72 | 0 | 14,544 |
| Replay all decisions since acknowledgment | 792 | 0 | 0 | 0 | 16,776 |
| Verified ledger | 792 | 0 | 0 | 0 | 69,243 |

The adjacent comparison drops a still-open note on the next unchanged update. The last-acknowledgment comparison loses a conflict once the answer returns to its starting value. Full replay can recover both from a trusted list of policy versions and job positions. The ledger instead stores each selected current answer and a summary of pending changes, plus scope, delivery and retry information. It does not grow a list of all prior epochs.

## How much does checking a handoff cost?

Median total time in milliseconds for three additional sweeps on an Apple M5 with Python 3.12.13. Each sweep covers 72 enrollments, 288 updates and the scheduled acknowledgments. Methods alternate or rotate by history and repetition. Timings exclude generating fixtures, preparing the expected results, scoring, fault probes and measuring final storage. These are local observations without network traffic.

| Implementation | CPU ms | Wall ms |
| --- | ---: | ---: |
| Previous step in memory | 3.177000 | 3.231954 |
| Last acknowledgment in memory | 3.114000 | 3.153247 |
| Replay in memory | 3.857000 | 3.897460 |
| Verified ledger on disk | 393.991000 | 406.599581 |

The three in-memory methods reconstruct the set of open IDs from trusted jobs and a catalog of immutable rules. Logical bytes count compact references to the selected positions and versions. They exclude shared inputs, subscriptions and runtime overhead. The ledger also reconstructs and checks each offered decision, rechecks access, generates summaries and acknowledgment tickets, and commits to SQLite. Its logical size includes row keys, body and checksum. Its 72 separate files occupied 909,312 bytes in this run.

### A closer comparison on disk

The separate [application experiment](application.py) requires both implementations to reproduce the full substantive summaries, including affected goals, update counts, epochs and observed answers. Both use a fresh SQLite connection per operation, an immediate write transaction, full synchronization and one database per history. The application trusts ordered local data and reviewer input. It does not handle an external receipt, changing authority or duplicate deliveries. This isolates the product choice for an existing trusted service, without claiming equivalent guarantees.

| Implementation | Found | Missed | Unnecessary | Logical bytes | SQLite file bytes | CPU ms | Wall ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Application | 792 | 0 | 0 | 48,243 | 675,840 | 93.306000 | 106.271293 |
| Verified ledger | 792 | 0 | 0 | 69,243 | 909,312 | 410.822000 | 424.662956 |

If one trusted service owns all events, the application is a strong option. The case for the extra work is a receiving service that must independently verify another worker's input. These measurements do not compare commercial products.

## Failure controls

The main study rejected 66 delayed tickets, denied 72 updates during permission loss and recognized 72 repeated deliveries plus 66 repeated acknowledgments without applying them twice. No pending entry was added or dropped by those retries.

The separate restart test uses five Node.js table stamps and a Python SQLite receiver. It stops four child processes using an abrupt exit at the commit boundary. For both an update and an acknowledgment, a retry after a pre-commit stop completes the operation. A retry after a post-commit stop returns `duplicate`. At each recovery the host first withdraws access just before commit. All four attempts deny. Restoring access permits recovery, and a stale ticket is rejected. The final queue contains only review and citation. This tests process exits on one host. Power failure, multiple machines, compromised files, missed source events and external side effects are outside the experiment.

## Reproduce

Run from the repository root with Python 3.11–3.14. Node.js 22 or 26 is also needed for the restart command. The synthetic policies use pinned fixture tables. The timed runs are machine dependent.

```sh
export PYTHONPATH=src
python3 -m experiments.ledger --details
python3 -m experiments.ledger --measure
python3 -m experiments.ledger.application
python3 -m experiments.ledger.application --measure
python3 -m experiments.ledger.restart
```

The SHA-256 of the detailed study, including the final line feed, is `c67c3ebbf0df6e6a259618518d96091fa59f9ffa50aabc65ca0acb98050fb031`.
