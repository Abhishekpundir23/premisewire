# Can a writer bound a backlog and still confirm the right actions?

27 December 2026. Freeze the protocol implementation, this plan, workload, runner and scorer with the [previous comparison](../correction_contention/PLAN.md) fingerprint locally before measuring. Publish positive and negative results together. Measure local queues on scripted arrivals. Keep the small correctness run and real timing samples separate.

## Arrivals

Reuse the [216 synthetic conversations](../correction_frames/PLAN.md). Prepare all menus and any Show all steps before the clock starts. Each final reply is a unique conversation with an independently retained action. Randomize whole conversations with Python Random seeded by 800000 plus the one-based round number. All methods see the same order. Four callers each offer 54 submissions without waiting for earlier acknowledgements.

- **Paced** offers four replies every 10 ms for 54 waves. Each caller submits once. Rotate the first caller with each wave.
- **Burst** offers 36 replies together every 90 ms for six waves. Each caller submits nine consecutively. Rotate the first caller with each wave.

Both profiles advance the starting caller by six positions per round so each caller gets nine slow offers across the six rounds. Schedule from a common start using a monotonic clock. Keep late arrivals on the original timeline. For the first offer of each block of 36, simulate a slow permission source by sleeping 8 ms on its first grant check under the writer lock. Other reads use in-memory grants. Each trial starts with an empty decision log in a separate SQLite file.

## Execution

Compare three policies within one process. This adapts the earlier writer to scheduled arrivals instead of synchronous clients. Avoid transporting application callbacks across processes.

- **Direct** has one serial thread per caller. Each resolves the action at service time and submits directly to the shared queue.
- **Scripted** has one FIFO writer. It already holds the intended actions in order. Both reference paths queue the entire trace and recheck live grants on submission.
- **Receiver** admits at most 16 unfinished submissions and at most four per caller, including the active one. One writer rotates among callers and resolves the original action by caller and key when its turn arrives. Record busy offers without immediate retry.

Use every permutation of method order once across six rounds. Alternate which arrival profile runs first. Run 36 fresh child processes per CPU setting, first one then four logical CPUs in Linux containers with 512 MiB each and swap disabled. Use the same Python build and local writable container layer for both. Collect the actual CPU affinity. These are constrained runs on a single host. No physical budget PC is represented.

## Scoring and failure criteria

Count confirmations within **20 ms of intended arrival** over all offers. This is an experimental target. An explicit busy response counts as a miss even if immediate. Distinguish late confirmations and busy offers. Report timely counts per caller, the lowest per-caller count and the difference between best and worst per run. Compare completion costs only alongside coverage.

For accepted work compute nearest-rank p99 of wait until service, p99 until verified completion and the longest response, all from intended arrival. Reconstruct peak in-flight work from admission and completion times including service. For the references, count from immediately before executor submission. Report totals across six rounds, medians of per-run statistics and extreme waits and depths. Time process CPU from dispatch through drain. Measure peak resident memory for the fresh process including setup and retained results up to drain, before post-run verification. Exclude post-run recovery from resource and latency figures.

Require each caller's decisions in admission order. Check every receipt, selection, route and sequence against the reopened log. A busy offer must have no decision. Simulate losing all confirmations by retrying every offer once serially through the durable queue after reopening. Require the original sequence for previously saved actions, a first decision for busy ones and exactly 216 distinct final records. Reject any inconsistent trial, capacity violation or failed database integrity check. Test an actual process exit, changed grants, a delayed journal correction and abandoned receipts separately without timing thresholds.
