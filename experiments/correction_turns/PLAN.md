# When should a later reply go first?

28 December 2026. Freeze the sender extension, this plan, runner, scorer and
[prior study](../correction_batch/PLAN.md) fingerprint before timing. A local
prototype helped later arrivals at the expense of earlier ones. Test whether
the gain survives route validation, overlapping arrivals and recovery with
new shuffles. Count all runs. A faster follow-up alone cannot justify changing
the default.

## Host contract

The host knows the intended answers, authenticates every action on each
attempt and independently supplies the original conversation, dependency
group and follow-up flag. Use the existing 64-row sender, one reviewer,
16 receiver slots, four per caller and one live ticket per caller. Save
all due inputs that fit in one transaction per pass, then pump. Preserve
overflow at the host in arrival order. Request a 250 µs sleep while waiting
for completion, shortened for the next due time. Keep SQLite FULL.

Compare the unchanged fair sender with three ordered schedulers. Strict
checks routes without advancing follow-ups. One and Two allow that many
follow-ups ahead of each waiting ordinary head. The earliest follow-up has
to be free of earlier work in its group and conversation. A newly constructed
scheduler protects each existing head even if it was just overtaken.

## Arrivals

Shuffle the [216 original cases](../correction_backlog/trace.py) with seeds
800015 through 800018. Use the [follow-up trace](../correction_outbox/runner.py)
with four rotating callers, seven earlier replies and two follow-ups per
caller in each of six waves. Keep the 8 ms delay on the first grant lookup
of the first case in each wave. Schedule all eight follow-ups 5 ms after
the first 28. Unless specified, every conversation is independent.

- Spaced starts one wave every 90 ms.
- Linked uses the same times. For each caller within a wave, the fourth
  earlier reply and both follow-ups share one dependency group.
- Stream compresses the spacing to 30 ms so waves can overlap.
- Restart uses Stream. On the first pass reaching 72 distinct admissions,
  close the sender before collecting the outstanding tickets. Drain the
  receiver. Reopen both stores, check the retained keys and their committed
  choices, then manually retry these uncertain actions with authorization.
  Include the whole interruption in latency. This models lost tickets and
  clean process recovery, without a power failure.

Rotate profiles by one each round. For methods in table order Fair, Strict,
One, Two, add the zero-based round modulo four to indices 0, 1, 3, 2. Every
method follows each other one once per profile. Use a fresh Python process
per trial. Run 64 trials per CPU setting with one then four logical CPUs
in Linux containers limited to 128 MiB, swap and networking disabled, on
the same host and image. Report physical low-end hardware separately.

## Measurements and failure rules

Measure from intended arrival through the return of the collecting pump,
including recovery. Count confirmations within 20 ms separately for both
cohorts. Report medians of trial p99 delays (nearest rank), median wait
from durable save to first authorization attempt, per-caller worst waits,
peak saved backlog, full passes, process CPU time through close, combined
file sizes, process write bytes where available and peak RSS before audit.
Compare each method with Strict on matching cases. Count individual gains
and losses at the deadline, order inversions within callers and changes
in global decision sequence. Timing cannot establish a starvation bound.

Reject any lost or wrong decision, duplicate first decision, wrong replay
sequence, broken route order, missing or unexpected retry, excess bypass,
premature offer, incorrect capacity or schedule, incomplete drain or changed
trial coverage. Reconstruct the expected turn from outstanding saved inputs
at each attempt. Reopen every review log and replay every submission against
its original intended answer. Test revoked and stalled actions, incorrect
host assumptions and linked stages of one conversation separately. The
short run tests correctness without timing claims.
