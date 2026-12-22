# When can the reviewer still rely on the answer?

A QA worker recorded Unit passing before Build. The release archive
originally agreed. During a later lookup the owner withdrew permission.
A service checking only at the start returned the old finding. A second
authority read caught the withdrawal and withheld the answer. If the
worker had already lost access before opening the review, both live
methods skipped the archive entirely.

## Which reads mattered?

The [plan](PLAN.md) crossed six synthetic build histories with four
previously accepted answers and 15 display schedules. Of the 360 displays,
120 had a supported current answer. On the other 240, the host needed
to withhold the answer.

| Method | Correct current answers out of 120 | Obsolete answers out of 120 | Missed answers out of 120 | Unsupported claims out of 240 | Authority reads | Archive attempts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cache alone | 24 | 96 | 0 | 240 | 0 | 0 |
| Cache with authority | 24 | 0 | 96 | 72 | 720 | 0 |
| Live script, one check | 120 | 0 | 0 | 96 | 360 | 312 |
| Live script, two checks | 120 | 0 | 0 | 0 | 720 | 312 |
| Checked refresh | 120 | 0 | 0 | 0 | 720 | 312 |

* **Cache alone** repeated the prior packet in all 96 cases with a
  verified replacement. In 46 of those cases the evidence finding also
  changed. The other 50 kept the same label under a new revision.
* **Checking the cache against authority** detected that the 96 new
  revisions invalidated the cached answer. Without a live lookup it
  could neither supply the replacements nor detect 24 outages, 24
  journal substitutions and 24 record mismatches under unchanged
  approvals.
* **A second authority read** cost the script 360 more callbacks. It
  prevented 96 unsupported claims after an in-flight withdrawal, extra
  poll, correction or generation change. In the 24 cases combining
  withdrawal with a failed read, the one-check script had already
  withheld the result because the read failed.

**The two-check script matched the product on display decisions and
logical reads.** The script was given trusted inputs and a checked table
of possible outcomes. The product also rechecks the historical handoff
and gives a second service an exact message to verify. No timing,
maintenance cost or customer advantage follows from these counts.

## What did each refresh say?

| Status | Displays | Archive attempts | Meaning |
| --- | ---: | ---: | --- |
| current | 24 | 24 | The original answer still checks out. |
| replaced | 96 | 96 | A new authorized revision supplied the answer. |
| withdrawn | 24 | 0 | The host had withdrawn permission before opening. |
| recaptured | 24 | 0 | Another observation changed the context. |
| unavailable | 72 | 72 | The service could not verify the active record. |
| changed | 120 | 120 | Authority changed during the read, including 24 failures. |

A checked record with missing positions still supplied a valid answer in
30 of the 120 supported displays. Its evidence finding remained
uncertain. Counting this as a failed lookup would hide the difference
between a known gap and an inaccessible archive.

## Reproduce

Run from the checkout with Python 3.11+ and Node.js 22+.

```sh
PYTHONPATH=src python3 -m experiments.build_refresh
```

Python and Node.js produced and verified the same 360 refresh packets.
The [simulated host](policies.py) changed its authority object in place
during the lookup. Each verification replayed the original schedule from
the start. A fresh real request may encounter a different transition and
reject the earlier message.

Each reader refused 408 negative cases. These included 360 changed
statuses, 24 replays after withdrawal and 24 altered historical packets.
The latter failed before consulting either source. Costs in the table
count a single refresh per schedule. A second worker verifying that
message locally repeats the checks.

The 360 refresh messages totaled 162,894 canonical bytes, excluding the
historical packets, host inputs and transport. Their SHA-256 in fixture
order, adding a single LF to each only for hashing, was
`d23a521f5b9ac52691217cab6076ba31385e3acbcd45aa2a3197e493f4e3aa0c`.

The [fixtures](cases.py) model approved targets and responses in memory.
They do not exercise a database, real threads or a remote service. An
unsupported claim may still have a coincidentally correct label. A
changed generation only helps when the host records the change. No
method can detect a host replaying an entire outdated bundle or a
withdrawal after the final check. The schedules describe possible
failures, with no estimate of their frequency in production.
