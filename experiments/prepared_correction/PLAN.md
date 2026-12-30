# Should a local assistant keep a verified correction open?

30 December 2026. Fix the following protocol before measuring the new
reader. The [source observer study](../replica_observer/RESULTS.md) found
that the position of a correction dominated the cost of repeated reads.
A local exploratory test suggested historical verification was expensive.

## Same edits and permissions

Compare fresh verification on every request with verification once per
open context. Both readers use their own live SQLite observer, permission
connection and receiving store. They follow the same approved edit.
The first independent report agrees. Seed each receiving store with that
publication. Withhold the next delivery, a new failure, and announce its
pin. Verify the same single update, the new conflict, active report
counts, canonical answer bytes and text. Check denial and renewal at
an unchanged pin. Reopen from the original approval after closing the
reader and observer. Refuse an earlier receipt and a delayed host pin.

Separately replay the [32 delivery sequences](../correction_answers/PLAN.md)
from their approved edits. Reopen the prepared context at the simulated
restart. Match all 320 display and refusal decisions, including identical
wire bytes and rendered text. Send those results through the independent
Node.js verifier. Keep raw evidence and packets in memory or temporary
directories.

## Cost and decision

Use 8, 128, 512 and 2,048 events. Place unrelated reports before or after
the correction. Cross with rollback journal and WAL, and alternate which
reader goes first. Shuffle these 32 pairs with seed 87000 plus the pass
number (0, 1, 2). Run each pass in a new Linux process on one CPU with
64 MiB, no swap and no network. Do not time the Node.js replay.

- Measure preparation including context entry. Charge it separately from
  recovery and display. Fresh verification pays at every read.
- Measure recovery including grant reads, the first observation after the
  failure, suffix retrieval, receiving store work and structured answer.
- Measure five renders from each retained receiving journal. Summarize
  the median for each reader in each pair. Report the slowest single
  display too. Count all access checks.
- Time reopening the observer, receiving journal and historical context
  where used, followed by one display. Keep the process and grant
  connection warm. Time historical verification, two grant lookups and
  counting separately as diagnostics outside the main timers.
- Estimate the renders needed to recover setup by dividing setup time by
  the paired saving per warm display and rounding up. Mark a nonpositive
  saving as never. Give no credit for faster recovery.
- Record peak process RSS. In separate runs use `tracemalloc` to compare
  retained Python allocations with 16 active contexts and after closing
  them. Share the same host inputs. Exclude inputs and list allocation.
  Repeat three times for early and late edits at 8 and 2,048 events.

Keep this opt-in if all outcomes match, the median warm cost for late
edits at 2,048 events is below twice the prepared early cost, and at least
ten of those twelve late pairs repay setup by the third display. Report
the cost of one-off reads and memory even if the thresholds are met.
