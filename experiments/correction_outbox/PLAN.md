# Can a sender clear a burst without flooding the reviewer?

27 December 2026. Freeze this plan, sender, runner and scorer with the [backlog study](../correction_backlog/PLAN.md) fingerprint before collecting measurements. Publish all three workloads and all four methods even if durable sending costs more than direct submission. The 20 ms threshold is an experimental target.

## Workload and order

Use the same 216 synthetic conversations, pre-registered openings, four callers, randomized orders and slow authorization lookups as the backlog study. The first action of every 36 sleeps 8 ms on its first grant check under the SQLite writer lock. Preserve intended arrival times even when a method falls behind.

- **Paced** sends one per caller every 10 ms for 54 waves.
- **Burst** sends nine consecutive actions per caller, 36 in all, every 90 ms for six waves.
- **Follow-up** sends seven per caller every 90 ms, then two more per caller 5 ms after each wave starts. The last eight arrive during the simulated stall on the intended timeline. Count these separately even when the sender is late.

Each of four rounds uses the same shuffled cases across all methods and profiles. Rotate the profile order. Use a balanced four-row order of methods (indices 0,1,3,2 with offsets 0 through 3 modulo four) so every method follows each other method once per profile. Run each of 48 trials in a fresh process on one logical CPU and repeat on four. Use the same Linux container image, writable layer type, 512 MiB limit and disabled swap. These are resource limits on one machine.

## Four delivery paths

**Direct** reuses the earlier reference. An unbounded executor per caller queues the whole trace in memory. Each task resolves the original action independently at service and submits to the shared database. The worker returning from `queue.submit` ends the timer, before the host reads its future. This gives direct submission an optimistic baseline. There is no durable sender or busy response here.

For **immediate**, **backoff** and **fair**, start the same 16-slot receiver with at most four outstanding deliveries per caller and one shared 64-row private outbox. Save each due reply in order. If full, keep the input at the head of the trace until space opens. Pump once per pass. While work remains, request 250 µs of sleep between passes or wake for the next arrival if sooner. If idle, sleep until the next arrival. Check the exact caller, key and packet independently before every offer. The receiver resolves the original action at service and verifies fresh grants. No artificial delay in sender checks. The authorizer and action resolver use trusted in-memory fixtures.

- Immediate tries again on the next pass after busy. Pause that caller at its first busy reply each pass.
- Backoff keeps the same order with 1, 2, 4, 8 and then 16 ms minimum intervals after consecutive busy responses for an action.
- Fair also uses backoff and rotates successful callers behind waiting callers. Allow one outstanding ticket per caller and at most one attempt per caller per pass. This intentionally leaves some receiver capacity unused.

## Measurements and rejection rules

Count a confirmation only after the host gets the verified result. For an outbox this is the return of the collecting pump, including durable row removal and any other work in that pass. Use original scheduled time as the start. Record every authorization attempt, durable enqueue return, ticket admission, service start, receiver completion and host confirmation. Direct uses executor submission as its only attempt and admission. Count extra offers, distinct actions retried, on-time and late totals, and on-time results for first-try, retried and follow-up actions separately. Compare the slowest caller's on-time count and the spread between callers within each trial. Report nearest-rank p99 and worst end-to-end time. Reconstruct peak outstanding work from durable enqueue to confirmation and from admission to receiver completion. The latter is executor backlog for direct. Include full-outbox deferrals and keep them distinct from receiver busy responses.

Report pooled counts, median per-run metrics and extremes. Time process CPU through drain including sender work. Sample peak process RSS including setup before the audit. Keep timing data local. Require all 216 confirmations, exact scheduled routes and per-caller order, no skipped attempts, no exceeded limit, and consistent timestamps. Reopen each review database and replay all acknowledgements as lost. Require all 216 original sequences, choices, stages and conversations to survive with no extra decisions. Check SQLite integrity. Test interrupted admissions, actual process death, denied retries, changed grants and resumed traffic separately without wall-clock targets. Stop on any failed check. The default short run checks correctness only.
