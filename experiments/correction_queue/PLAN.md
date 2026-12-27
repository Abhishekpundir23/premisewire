# Can two workers record a retried correction once?

27 December 2026. Freeze the plan, evaluation code, prior fixtures and queue and routing implementations locally before scoring. Report failures. This is a delivery test on synthetic data. No inference, external service, change to evidence or claim about exactly-once downstream effects.

## Scenarios

Use the [32 previous histories](../correction_expansion/cases.json) as controlled fixtures. For every history create a pair of distinct conversations on each of three paths. Use the same menu, writer, journal, grant, request and authenticated selection within each pair. Give each conversation an independent ID. The 96 pairs therefore represent 192 legitimate review entries.

- Short list. Choose the intended ID if present. Otherwise choose explicit None.
- Full chronological list. Choose the intended ID or explicit None.
- Short list followed by Show all. Choose the intended ID or explicit None on the appended display.

These are scripted actions. The receiver knows each original action independently. Before opening the expanded stage attempt the final answer too early. After opening it, retry Show all. After the final decision send that earlier action again. Neither retry may create an entry or reset progress.

## Delivery comparison

Label the conversations A and B within a pair. Run four attempts before a simulated restart. Worker 0 receives A twice, worker 1 receives B then A. Reopen the queue, clear worker memory and deliver B to worker 0 and A to worker 1. Alternate which conversation plays A between pairs. This is a deterministic serial schedule across two handles. Check real contention and abrupt process exits separately in [process tests](../../tests/test_correction_queue_process.py).

On each of the six valid attempts run the existing stateless verification with the correct retained context. Compare policies for deciding when a successful final answer adds a local review entry.

1. Record on every valid reply without routing.
2. Check the conversation and stage envelope, then record on every valid reply.
3. Check the envelope and remember completed conversation IDs per worker until restart.
4. Check the envelope and give both workers an ideal persistent set of **inner reply bytes**.
5. Check the envelope and give both workers an ideal persistent set of **conversation IDs**.
6. Run the actual SQLite queue. Require a stable sequence on retry and read the durable rows back in order.

The two ideal sets assume atomic shared membership and insertion. They are reference policies with no implementation cost measured. Count missing legitimate conversations, extra records beyond the first per conversation, and total entries. A refusal on the normal path fails the run. Measure envelope overhead for the first transmission of every action, including Show all, excluding transport and the trusted action channel.

## Negative controls and decision

Before normal delivery, exchange A and B's packets in both directions. Check whether each route verifier would admit the wrong origin. Keep these probes out of normal policy counts. For each final packet repeat the check before delivery and after completion with permission revoked, a later grant generation, and a fresh journal and grant after correction. Use the same withdrawal and replacement as the previous study. Compare verification before any duplicate filtering. Also attempt one different valid selection after completion per conversation. No queue probe may add a row, return a stale receipt or overwrite a decision.

Advance the local queue only with **zero** missing, extra, crossed or stale results, no accepted early or conflicting answers and no sequence discrepancies. Expect the ideal conversation-ID set to match on valid final deliveries. Report the retained menu, Show all and display byte counts from the database. Separately measure the empty and populated SQLite file size and page size locally. Physical allocation depends on platform. Include a denial, renewal or correction even for completed retries. A refusal cannot establish whether an earlier attempt committed.
