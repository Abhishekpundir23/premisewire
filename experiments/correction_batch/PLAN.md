# Does saving a group sooner also deliver it sooner?

27 December 2026. Freeze the sender extension, this plan, workload runner, scorer and [previous study](../correction_outbox/PLAN.md) fingerprint before collecting results. Earlier local prototypes suggested faster storage under bursts and occasional slow paced runs. Test the public API independently with the original four permutations of cases and four additional shuffles. Retain all outliers and report regressions.

## Two choices in the host loop

Use the same 64-row sender, fair policy, 16 receiver slots, four per caller and one reviewer throughout. Compare four combinations.

| Method | Due replies taken per pass | Save transactions |
| --- | --- | --- |
| Serial all | As many as fit | One per reply |
| Batch all | As many as fit | One per pass with input |
| Serial four | Up to four that fit | One per reply |
| Batch four | Up to four that fit | One per pass with input |

At the start of each pass take only currently due arrivals that can fit. Never wait to fill a group. Keep excess inputs at the head of the original trace. Call `pump` after saving, including when the outbox is full. A pass with overdue input and available room can run immediately. Otherwise request 250 µs of sleep while pending, wake earlier for the next arrival or sleep until it when idle. Use the same independent sender authorization, receiver action resolution and live grant checks in each path. Keep SQLite synchronization at FULL. No extra sender competes for receiver capacity in this study.

## Arrivals and repetitions

Use all 216 synthetic conversations in each trial. Prepare opening menus and expansions before timing. Shuffle by the earlier rule with seeds 800001 through 800008. Keep the 8 ms sleep on the first grant check for the first case of every block of 36. Each of four callers schedules 54 replies.

- Paced sends four replies every 10 ms.
- Burst sends 36 every 90 ms, nine consecutive replies per caller.
- Follow-up sends 28 every 90 ms and eight more 5 ms later, seven and two per caller respectively.

Rotate caller order as in the [original traces](../correction_outbox/runner.py). In each round rotate the first profile and use method indices 0, 1, 3, 2 in table order with the round offset added modulo four. Each method immediately follows every other method twice per profile. Use a fresh process for each of 96 trials per CPU setting. Run one and then four logical CPUs in Linux with 512 MiB memory, no network and swap disabled. Keep the same container image and writable filesystem type. Real low-cost machines require separate testing.

## What counts

Measure from **intended arrival** even when the host falls behind. Save time ends at return of the individual enqueue or the shared successful group call. This is the first time the host can release its input. Confirmation ends at return of the collecting pump after durable review and sender cleanup. A 20 ms deadline is an experimental target for each clock. Count later arrivals separately. Measure the earliest admission for each distinct due time. For each trial calculate median first admission across its waves, nearest-rank p99 save and confirmation, counts by caller and the spread between their on-time confirmations. Report pooled counts, medians of trial statistics, extremes and paired improvement counts on matching shuffles. Compare the four new shuffles separately on burst save time.

Track sender save transactions and deferrals on a full outbox, peak outstanding work on both sides, process CPU time through drain and peak resident memory including setup before audit. Record the combined closed database file sizes and, where available, the change in Linux `/proc/self/io` `write_bytes` from dispatch through close. The counter covers the process including both SQLite files and their journals. Neither measure is a hardware write or energy benchmark.

## Failure conditions

Require exactly one offer per action, every save before its offer, one save timestamp per batch, valid group limits, all confirmations and empty stores of pending work. Reopen the outbox to check that it drained. Verify each original route, selection, sequence, caller order, replay as a duplicate and database integrity with the existing [review log audit](../correction_backlog/trace.py). Reject wrong schedules, excess depth, lost input or inconsistent trial coverage. Separately interrupt group insertion and receipt collection, force a lost save result, change authorization, and test full, invalid and repeated inputs without timing thresholds. The default small replay is a correctness check only.
