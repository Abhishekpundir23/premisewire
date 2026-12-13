# Can two workers record the same decision?

In **1,000 simultaneous trials and 12 ordered trials**, the local inbox recorded no duplicate, stale or blocked completions. The database observer found no disagreement between the saved decision and the checkpoint in the transaction that wrote it. A concurrent publication can still make a recorded decision stale immediately after commit.

[Run the interactive replay](inbox.md#try-it) or reproduce the [experiment](../experiments/inbox.py) from the repository root with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.inbox --timing --rounds 250
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_inbox*.py' -v
```

## What competed

Each trial starts with a checked recommendation for a coordinator whose two inputs share the build result. Two workers deliver the same reply while a third publishes one of four changes. Each worker opens its own SQLite connection. The expected states below apply when the publisher commits first.

| Publication | State on arrival | Required step | May record the earlier reply? |
| --- | --- | --- | --- |
| New build evidence, still positive | Stale | Refresh | No |
| New build evidence, now negative | Stale | Withdraw | No |
| Unrelated documentation correction | Current | Refresh | Yes |
| Build unavailable | Blocked | Request | No |

For each change, the experiment fixes the publication before, between and after deliveries, then starts all three workers together at a barrier 250 times. It checks the outcome allowed by the observed revision. An eligible first response should commit once. If the publisher wins and invalidates the evidence, both deliveries should leave the request open.

The experiment reopens each file, restores any missing source, rejects a cross-request replay, completes a separate new request, then retries the older reply. The two IDs are intentionally independent in this panel. A separate process test exercises explicit replacement.

| Observed failure | Ordered, 12 | Simultaneous, 1,000 |
| --- | ---: | ---: |
| More than one completion write for the original ID | 0 | 0 |
| Stale or blocked completion | 0 | 0 |
| Missing request or lost acknowledged completion | 0 | 0 |
| Unnecessary retry of a current reply | 0 | 0 |
| Wrong outcome, checkpoint or write transaction | 0 | 0 |
| Wrong outcome after reordered delivery and retry | 0 | 0 |

An experiment-only SQLite trigger captures the original request's completion writes and the installed checkpoint **inside the transaction**. The observer compares those writes with full replay. A [control test](../tests/test_inbox_study.py) deliberately overwrites an unchanged result twice under stale and unavailable checkpoints. Although the final row still looks correct, the observer counts both repeats, one stale write and one blocked write.

[Process tests](../tests/test_inbox_process.py) use separate interpreters and interrupt both publication and delivery just before and after commit. Before commit, reopening shows the previous state. After commit, a retry sees the saved state. When replacement competes with delivery, a successful replacement closes its predecessor. An original delivery that wins leaves no new ID. An [additional test](../tests/test_inbox.py) restores the original evidence after a temporary dispute and confirms the superseded ID stays retired.

These tests exercise SQLite on a local machine. They do not simulate a disk failure, a second database, a remote side effect or a malicious host.

## Full replay versus retained context

All 550 deliveries matched the complete `verify_reply` output field for field. In the [450 delayed cases](late-results.md), 210 were current and 240 stale. There were 185 current replies with a changed network fingerprint and 93 stale replies with an unchanged action. At the outage point of 100 additional cases, 50 were blocked and 50 remained current.

Both paths share the receipt format, action policy and output formatting. Full replay derives the result again from three trusted histories. Registration in the inbox validates the baseline and reviewed histories once per request. The host validates each subsequent publication against the stored writer cursors. Delivery uses the installed capture and the original receipt and relevant local hashes. The comparison tests consistency between these paths. It cannot establish that a common policy or the original observations were correct.

### Retained data for five pending requests

The full replay control shares three distinct UTF-8 source documents across all five requests and stores one request-to-target map. The inbox measures the UTF-8 lengths of its stored checkpoint and five request contexts. The long case adds 256 irrelevant notes to the common build history.

| Additional notes | Sources + map | Checkpoint + request contexts |
| ---: | ---: | ---: |
| 0 | 2,590 + 64 = 2,654 bytes | 2,435 + 3,067 = 5,502 bytes |
| 256 | 30,390 + 64 = 30,454 bytes | 2,437 + 3,067 = 5,504 bytes |

These are logical payload sizes before delivery. They exclude SQLite pages, indexes, the separate key and revision columns, replies in transit, completions and the host's archive. Full replay retains less information for short cases. The inbox saves about 82% of the measured context bytes on the long case. This does not imply the same reduction in on-disk usage.

### Time per batch of five requests

Medians of nine batches on an Apple M5 with Python 3.12.13, in milliseconds. Repeating the experiment will give different timings.

| Operation | No extra notes | 256 extra notes |
| --- | ---: | ---: |
| Issue five replies, common to both | 2.583 | 28.488 |
| Full replay setup, map only | 0.001 | 0.001 |
| Full verification, no persistence | 4.003 | 43.156 |
| Inbox setup, two publications and five registrations | 5.794 | 37.898 |
| Inbox first checks and committed records | 1.784 | 2.005 |
| Inbox duplicate rechecks | 0.437 | 0.449 |

Full replay starts with the source strings in memory. The inbox pays for validation and storage up front. On the short case, setup plus first delivery costs more than replay. On the long case, much of the work shifts into setup. The clearest benefit here is repeated checking after registration. This experiment does not measure customer workflows, sustained throughput or model accuracy.
