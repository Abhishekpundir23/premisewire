# How much history does a second reviewer need?

A host confirms attendance. A room coordinator then confirms the capacity and time. In meeting case `r1140`, the reviewer has already saved the host's message. Checking the two new messages together costs **179 bytes** with their evidence, **70 bytes** when the reviewer already holds the events and **290 bytes** if it must first extend its event cache. Sending the entire journal costs 216 bytes. Each figure includes the starting and closing pins.

Across 737 updates, sending new evidence saved **38.1%** relative to resending the full journal. Sending only the publication instructions saved **75.5%** when the reviewer already had the exact closing events. Fetching missing events solely to use this smaller format cost more than sending the evidence directly in every trial.

## What was compared

We used the [60 synthetic transfer histories](../transfer/cases.json) with fixed readings and their original message order. Unclear readings produce no event. For each history, we tried every partition into consecutive commits. Each interval starts after at least one commit and ends at the last commit. It must contain at least one new commit.

The 60 histories produced 445 partitions. Three one-event histories have no proper starting point. The remaining 57 histories supplied 737 intervals covering 1,717 previously saved events and 1,717 new events in 1,227 new commits. Counts include reused messages across overlapping intervals. For a history of length `n ≥ 2`, fixing one cut leaves `n − 2` other boundaries free, giving `(n − 1) × 2^(n − 2)` intervals.

For each partition, the [study](schedules.py) verified a full delivery from the empty journal. For every interval, it then verified both incremental formats. A [separate dictionary interpreter](../visibility/reference.py) computed the decisions and active report IDs at every commit. The study independently derived each receiver pin from the reference snapshots and checked both the complete and incremental decision reports, including hypothetical interior verdicts. All matched.

## Bytes and disclosure

| Strategy | Total bytes across 737 intervals | Evidence text sent |
| --- | ---: | ---: |
| Full PWJ1 from the empty history | 211,179 | 143,893 |
| Incremental PWJ1 from the saved pin | 130,752 | 72,051 |
| PWC1 with the exact closing events already cached | 51,833 | 0 |
| PWC1 plus a PWB1 extension of the opening cache | 232,433 | 72,051 |
| PWC1 plus a full PWB1 cache fill | 271,175 | 143,893 |
| Trusted application's new decision rows, if serialized | 85,032 | 0 |

Totals charge a full retransmission separately for each interval. Each journal frame contains a four-byte format tag and a 32-byte base pin. We add 32 bytes for the independently trusted target pin. PWJ1 adds five bytes per event plus UTF-8 evidence. PWC1 adds one byte per event. The study reproduced every cached instruction byte from just writer indexes and group endings. The instructions still reveal the writers' activity, ordering across groups and transaction boundaries. The cached events themselves contain evidence.

Each cache miss includes the actual PWB1 frame. Both full and incremental cache fills were decoded and checked. We assume the sender already knows the base and both sides have the policy. We exclude requests for a base, authentication, transport, storage, replies and retries. A pin alone cannot authenticate its source.

A trusted application can answer locally without a transfer. For comparison we measured the canonical UTF-8 JSON array of new verdicts and active report IDs for each interval, excluding the opening row and trailing newline. Even the cached update exceeded that array in 108 intervals. Incremental PWJ1 exceeded it in 698. The local rows answer one question and omit the underlying evidence and publication pins.

## Can one receiver's history stand in for another?

- All 445 full frames failed against a different receiver with its own valid target.
- In 516 intervals the opening contained at least two events. We split a previous commit or joined two previous commits while keeping the receiver, events and opening snapshot unchanged. Both incremental formats rejected the old base even with the correct target for the alternate history.
- All 737 cached updates failed when supplied with only the opening events.
- For each of the 737 cuts, we removed the boundary between its two neighboring commits. We retained the messages and marked the combined span as a gap. The reviewer accepted the actual gap record, refused to resume inside it and rejected substitutions in both directions between the complete and incomplete accounts. Claiming that the gap represented one known commit also failed in all 737 cases.

The gap reports left 1,489 of 2,948 findings unknown. Every confirmed finding held in the complete history. Without an independently trusted journal pin the ordinary final snapshot cannot distinguish these accounts.

## Recovery and growth

The [SQLite experiment](recovery.py) used each case once per mode, publishing messages in pairs and an odd last message on its own. Each reviewer started immediately before the last publication. Of 120 deliveries, 96 began with a nonempty saved history. We dropped the reply, reopened the database, checked the history and retried. All 120 retries preserved the exact history. Removing the last byte failed both before delivery and after recovery, with 240 rejections. Resending the frames alone took 6,435 bytes in PWJ1 and 2,251 in PWC1. These are database reopens within one process.

The [growth cases](growth.py) alternate one writer's assertion and withdrawal, publishing every event separately. Each run checks the expected verdict at every new commit up to the 2,048-event limit.

| Events at close | New events | UTF-8 bytes per evidence field | Full PWJ1 | Incremental PWJ1 | Cached PWC1 | PWC1 with refresh |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 1 | 1 | 80 | 74 | 69 | 180 |
| 16 | 1 | 1 | 164 | 74 | 69 | 180 |
| 256 | 128 | 1 | 1,604 | 836 | 196 | 942 |
| 256 | 128 | 384 | 99,652 | 49,860 | 196 | 49,966 |
| 2,048 | 1 | 1 | 12,356 | 74 | 69 | 180 |
| 2,048 | 1,024 | 1 | 12,356 | 6,212 | 1,092 | 6,318 |

Constant transfer size for one new event does not imply constant processing time. The in-memory journal copies the previous index to extend it. Cached updates validate the complete supplied event cache. The visibility query checks the original snapshots again.

## Local runtime

The [timing experiment](timing.py) prepared all frames, openings and answer keys before timing. After one warm-up it rotated the five methods through all five starting positions. Values below are median total milliseconds per sweep of 737 intervals on one Apple silicon Mac using Python 3.12.13. Verification of the benchmark outputs ran outside the timers. The measurements exclude database access, network latency and frame construction.

| Receiver | Apply only | Apply and query since opening |
| --- | ---: | ---: |
| Full PWJ1 | 45.08 | 122.06 |
| Incremental PWJ1 | 30.61 | 106.13 |
| Cached PWC1 | 55.65 | 129.97 |
| PWC1 with PWB1 refresh | 125.48 | 199.87 |

The trusted application rebuilt one question's decision rows and findings in 16.76 ms. It starts with the events and grouping already trusted. Its work excludes pin verification and hypothetical interior verdicts. The smallest transfer required more CPU than direct incremental PWJ1 in this run. The trials establish no production speed or reliability guarantee.

## Reproduce

Run from a checkout with Python 3.11–3.14. The study needs no model, network or external package.

```sh
export PYTHONPATH=src
python3 -m experiments.journal
python3 -m experiments.journal --details
python3 -m experiments.journal.timing
python3 -m unittest discover -s tests -p test_journal_study.py
```

The detailed JSON adds one row per saved opening with the case ID, group lengths, cut, transfer sizes, findings and unresolved gap count. Including the final line feed, it occupies 198,517 bytes with SHA-256 `5530ac74051ea2b81a83c0e386f83114398c5cd157fb47ad13e4bea33a3d4027`. The separate timing output varies by run.
