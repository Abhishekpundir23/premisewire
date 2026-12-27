# How much does routing a correction reply cost?

27 December 2026. Freeze the new cases, this plan, both codecs, peer and evaluation code locally before scoring. Include the earlier queue study fingerprint. Publish the plan and results together, including negative results. This measures transport and replay on synthetic inputs. It makes no claim about model quality, production traffic or user time.

## Fixed inputs and workload

Use 24 new English or multilingual histories with six each of 3, 5, 9 and 13 active claims. Include withdrawals and another writer's claims. At each size use writer identifiers of lengths 1, 2, 4, 8, 16 and 48. Use four named targets and two explicit requests for clarification per size. The labels vary the payloads. Reuse the [existing scripted choices](../correction_queue/PLAN.md).

For each history use short, chronological full and expanded menus in that order. Short chooses the target if visible and explicit None otherwise. Full and expanded choose the target or None. Expansion starts with an explicit Show all action on the short menu. Use a separate conversation for each ID width of 4, 16 or 48 ASCII characters. The four-character ID is a lowercase c followed by the zero-padded three-digit value of three times the history index plus the path index, starting at 000. Pad on the right with x for longer IDs.

Send the original menu once per conversation. Send each action once and then retry it 0, 1 or 3 times. Choose the retry count by indexing that tuple with the sum of the zero-based history, path and width indices modulo three. Reopen the SQLite queue for each retry. Count both the first transmission and the complete schedule. A retry repeats the exact action.

## Alternatives

1. **JSON** carries the canonical routed envelope.
2. **PWS1** carries the same full digest, conversation, stage and choice in binary. Use the independent Node.js encoder for frames entering the Python queue.
3. **JSON reply with a separate route** assumes the existing transport already authenticates conversation and stage with the message. Send just the existing canonical reply. Check the independently supplied transport route and reconstruct the envelope before queueing.

Also count two diagnostic byte costs. Base64 uses standard padded encoding for each PWS1 message. The second assumes an already routed binary channel that supplies the PWS1 header, leaving only the digest and selector including any ID. This last number is an accounting control. No such public codec is offered. Count menu bytes in all comparisons. Exclude transport framing, journal synchronization, receipts, authentication and the trusted action channel.

Report aggregate bytes, costs at each ID width and on each menu path, including the cost with no retries. Require at least **30% fewer total bytes** than the full JSON envelope under the retry schedule to advance PWS1 for binary channels. Report whether it also beats the JSON reply with a separate route. Compare retained SQLite menu, Show all and display bytes. Separately report local database allocation.

## Correctness

Each Python and Node.js codec must reproduce every envelope and binary frame exactly. Try a wrong conversation and stage, truncation and a trailing byte on each frame in each runtime. For the routed JSON control, a mismatch must be detected using independent transport metadata. Bare reply bytes alone cannot identify a conversation.

Run each of the three alternatives against a fresh queue. For every action, before recording and again after its retries, attempt revocation, renewal and journal correction. A corrected history withdraws the first eligible claim and appends its opposite. Test a different trusted choice as well. Require no stale or substituted acceptances, identical receipts including sequence numbers, the exact intended local rows and equal retained payload sizes. Treat any difference as a failure. Never apply a correction.

## Local processing

Measure Python and Node.js separately. Start with the same canonical submission. Check and forward JSON, pack and unpack PWS1, or extract the reply and restore the envelope from a trusted route. Require equality after every round trip. Rotate path order through six warm-up batches and 30 measured batches, one pass over the distinct actions per batch. Report the median and 95th percentile of per-action batch averages. Keep the timing and file measurements outside deterministic test expectations. Exclude process startup, fixture construction, network, queue transactions and user interaction.
