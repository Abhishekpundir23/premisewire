# What checking both live records changes

**The paired refresh returned all 96 supported second replies and
withheld all 576 unsupported ones.** A script checking both permissions
but trusting the saved first record showed 144 unsupported results.
Every one came from an outage, a changed target or a substituted first
row under unchanged approvals.

For example, one desk recorded jobs 1, 2 and 3 in separate saves. A
second desk confirmed 1 before 2, then 2 before 3. A later correction
puts 1 and 2 in the same save. That first correction alone proves the
histories differ. The reviewer can retire the earlier plan without
reading the second record.

## Saved reply or live evidence?

The [comparison](PLAN.md) uses 24 accepted openings and 28 scripted
schedules per opening. Costs count calls for one display attempt.
The scripts can reuse a previously verified table of possible outcomes.

| Method | Correct of 96 | Obsolete of 96 | Unsupported of 576 | Approval calls | First reads | Second reads | Avoidable second reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Saved files | 48 | 48 | 576 | 0 | 0 | 0 | 0 |
| Refresh second | 96 | 0 | 336 | 1,848 | 0 | 576 | 240 |
| Check both permissions | 96 | 0 | 144 | 1,584 | 0 | 408 | 72 |
| Paired refresh | 96 | 0 | 0 | 1,824 | 816 | 336 | 0 |

Of the 48 obsolete replies, 28 also had the wrong evidence label.
The other 20 still carried an outdated grant. An unsupported result may
coincidentally have the right label.

Checking both permissions saved 168 second reads over refreshing the
second record alone. Reading the first journal as well avoided another
72 second reads when the first lookup failed. This required 816 first
reads, including 216 closing rechecks. The closing recheck detected 72
additional failures after the second read had already succeeded. No
earlier observation could have predicted those failures. The paired
method made 1,152 journal calls overall, compared with 408 for the
script checking both permissions.

## What if a cached first record is sufficient?

The 144 differences between checking both permissions and reading
both journals depend on a specific requirement. At each of two
scheduled times, a live request for the first record must be able to
succeed. The script keeping a cached first row never makes either call.
Its failures here are counterfactual. They do not imply 144 wrong
labels or even 144 persistent outages.

Omit the six isolated first-record faults per opening, three on the
opening read and three on the closing read. Keep the combined
withdrawal and outage because authority independently rules out a
display. In the remaining **528 schedules**, both methods showed
all 96 supported second replies and withheld the other 432. Both
made 264 second reads. The paired refresh also made 600 first reads
and could supply the fresh first answer on replanning. Refreshing
only the second record still made 192 unsupported claims. This
[sensitivity check](../../tests/test_build_reopen_study.py) separates
the value of checking both approvals from the cost of requiring live
corroboration.

## Why the plan matters

| Status | Displays | What the receiver could use |
| --- | ---: | --- |
| Current | 48 | The checked second answer under the same grants |
| Replaced | 48 | A fresh second answer from the other desk |
| Replan | 96 | Only the newly checked first answer |
| Withdrawn | 48 | Neither answer |
| Recaptured | 24 | A new comparison is needed |
| Unavailable | 216 | Neither answer |
| Changed during the check | 192 | Neither answer |

All 96 replans stopped before the second lookup.

* **48 shared-journal revisions** changed the first grant even though
  the first relation stayed the same. The old plan refers to the
  earlier first packet. A new plan needs its own approval.
* **24 first corrections** changed the relation. In 16 cases this
  proved a difference immediately. Eight still left uncertainty.
* **24 new gaps** left the first comparison incomplete.

With fixed polls in these fixtures a first correction can remove the
need for a second question. In the eight cases that stayed uncertain
the other desk could still answer about the same jobs. The exact
plan changes because it binds the new first reply and conditional
counts. An additional poll can change the job pair itself. In the
[timeout control](../../tests/test_build_reopen_study.py), observing
the timeout separately moved the follow-up from jobs 1 and 2 to jobs
1 and 3 after a compatible first reply.

## Reproduce

Run from the private checkout using Python 3.11+ and Node.js 22+.

```sh
PYTHONPATH=src python3 -m experiments.build_reopen
```

Python and Node.js each issued and verified 672 refreshes, with
identical packets and callback sequences. Each refused 720 altered or
retired inputs, comprising 672 changed statuses, 24 replays after
withdrawal and 24 changed historical replies. The refresh packets
totaled 317,632 bytes. Their SHA-256 with one LF per packet in
[fixture order](cases.py) was
`79356d6823124170847b23af6efb2bbd5ff67d020d3105be235f44a2d8de92c7`.

These synthetic results count logical calls under a fixed display
requirement. They give no estimate of customer incident rates, database
latency or the reliability of a host supplying the approvals. See the
[separate timing study](TIMING.md) for local measurements.
