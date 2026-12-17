# Which follow-ups deserve another flag?

A reviewer last saw a failure. The checks passed and later failed again. Both review instructions say to check the verdict. Hiding identical instructions would conceal the intervening recovery. [Try this case in the offline desk](../../docs/review-updates.md).

On 126 simulated note displays from 16 histories, reading the interval avoided 31 repeat flags and matched all 70 updates identified from the required jobs. Comparing the review instructions alone missed eight updates. All unresolved items remained visible.

## Replay

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m experiments.review_updates --details > updates.json
```

The report includes per-display decisions, reference triggers and the methods that would raise a flag. The SHA-256 including the final line feed is `28502e57337ee6385afa32a6575bc1c8c3a855cafc0c538abb60eedba94e40aa`. Omit `--details` for totals.

## What counts

Each row represents one note at one display. An unresolved row has an action other than `retain`. A flag draws attention to it again. An unflagged unresolved row stays open. A missed flag means the reference called for another look and the method stayed quiet. A redundant flag draws attention when the reference detects no new activity.

The reference reconstructs verdict and original receipt currency from the selected jobs. It checks every observation from the opening to decide whether the note can stay. For an unresolved item it separately examines the interval from the last display, including its starting observation. The first unresolved display with no previous record, a changed grant or confirmation, a transition in a selected field or crossing a gap warrants attention. Repeating a display at the same outage adds no flag. The calculation withholds job comparisons for ineligible notes.

All four methods receive the same review decisions. **Every** flags each unresolved display. **First** flags only the first unresolved result per note lifetime. **Different** flags an unresolved result when its action, reason or list of changed fields differs from the prior display, including the initial unresolved display. **Interval** uses the reader's new attention label. The study checks the complete decisions and checkpoints against a separate calculation.

## Existing histories

The [routing corpus](../routing/RESULTS.md) provides 64 synthetic notes from 16 runs. The host displays each note at every observation after its opening. Across 37 queues, 25 note displays were clear, 70 had new activity and 31 remained open without new activity.

| Method | Flags | Missed | Redundant |
| --- | ---: | ---: | ---: |
| Every | 101 | 0 | 31 |
| First | 54 | 16 | 0 |
| Different | 62 | 8 | 0 |
| Interval | 70 | 0 | 0 |

Of the eight updates missed by Different, six kept the reason `changed`. Two kept `interrupted` after a gap. In Quill, the checks recovered after a timeout. A verdict-only note needed a flag both when the check timed out and when it recovered.

## Additional controls

Three scripted histories cover nine note lifetimes in 28 queues. They include a missed failure between two passes, a second field changing, two different baseline receipts, repeated visits to an outage, recovery, transitions after a gap, changed access on the same snapshot and replacement of a note under the same ID. Of 72 displays, ten were clear, 35 warranted attention and 27 remained open.

| Method | Flags | Missed | Redundant |
| --- | ---: | ---: | ---: |
| Every | 62 | 0 | 27 |
| First | 8 | 27 | 0 |
| Different | 21 | 14 | 0 |
| Interval | 35 | 0 | 0 |

Different missed six updates in the reruns, five around gaps and three after an access change. Separately, four invalid checkpoint transfers failed. A fork, a rollback, another note ID and a replacement instance were all rejected. Each underlying target and note passed without the mismatched checkpoint.

The schedules deliberately exercise the stated rules. Repeated observations of the same notes are correlated. This is a software consistency test. It does not establish how frequently these events occur, whether reviewers want every flagged event or how much time they would save. No alerts were sent.
