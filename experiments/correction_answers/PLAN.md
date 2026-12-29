# Can the reader show a current answer after a missed delivery?

29 December 2026. Fix the following sequences and comparisons before
running the full study. The [previous study](../correction_edits/RESULTS.md)
tested an approved edit at the moment of publication. Here the reader
must decide what can still be shown later. No model chooses the answer.

## Held-out sequences

Reuse the earlier SQLite review and approval procedure with a new pair of
tasks. Vary five independent binary choices. QA originally passed or failed
the task. Audit either agreed or covered the other task. QA reversed or
withdrew its assertion. A second Audit assertion is positive or negative.
It appears either immediately before or immediately after an unrelated
QA publication. These 32 new sequences share a script and vocabulary.
Use a separate example for development. Shuffle with seed 85001.

Each reader starts with the approved edit. Keep the original opening and
closing pins independently. One step is one request to show the answer.

| Step | Publication and delivery | Read permission and recovery |
| --- | --- | --- |
| 0 | Confirmed edit at both readers | Allowed |
| 1 | First later publication lost | Allowed, source unavailable |
| 2 | Second frame arrives without its base | Allowed, source back |
| 3 | Reopen both reader stores | Allowed |
| 4 | Late first frame arrives | Allowed |
| 5 | Complete push to the second publication | Allowed |
| 6 | No new event | Revoked |
| 7 | No new event | Reissued with a new generation |
| 8 | Audit withdraws its second report, delivery lost | Allowed, source available |
| 9 | Complete push to the withdrawal | Allowed |

## Comparisons

- **Last answer** uses the last verified display saved after a complete
  push at steps 0, 5 and 9. Require live access and the same display
  generation. It does not check the current pin.
- **Pinned cache** uses that same row and additionally requires the live
  pin. Neither cache fetches updates or recomputes on a miss.
- **Local** recomputes the answer from the journal delivered by normal
  pushes. Reject a stale copy.
- **Refresh** receives the same pushes. On a miss it may request a single
  suffix from its own saved pin to the independently authorized target.
  Recheck permission and persist only a checked journal.

Count a displayed answer as stale whenever its journal pin is old, even
if the verdict matches. Score wrong verdicts and wrong active report
counts separately against a reference built from the five input choices.
Count disclosures without access. A refusal is avoidable when access is
live and the reader could answer using the delivered state or the available
source. Steps 1 and 6 are the only required refusals. Keep verified
`unknown` distinct from a refusal.

A useful result requires zero stale, incorrect or unauthorized displays
and fewer avoidable refusals than the pinned cache. Also check that a
reader opening the last saved state can keep its recovery, reject old
deliveries and preserve withdrawals. Compare canonical packets and
rendered text with an independent Node.js reader.

## Cost

Time the two SQLite paths on one Linux CPU with no network or swap.
Report median and nearest-rank 95th percentile elapsed time for local
success, refresh when already current and successful recovery. Include
the store read, validation, in-memory grant checks and any suffix creation
and save. Exclude initial setup, normal deliveries, process startup,
reference scoring and Node.js comparison. Record peak Python RSS and
bytes of recovered journal frames. These synthetic timings exclude any
real transport delay. Publish only aggregate measurements.
