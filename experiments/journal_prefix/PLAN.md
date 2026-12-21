# Can a receiver reuse checked writer history?

Freeze this local plan before running the comparison. The primary question is how much first-delivery process CPU changes when replacing the list reader with the prefix reader. Compare each with inline delivery for the practical decision. Do not select a winner from a single timing or combine unlike cases.

## Matched cases

Two writers alternate assertions and withdrawals. Save each event separately. Start with 0, 124, 1,020 or 2,016 events, then deliver 32 more, 16 per writer. The largest case reaches the journal limit. Earlier evidence uses 16 ASCII bytes per event. Use three shapes for the new evidence.

* **Tiny** uses 16 bytes per row.
* **Repeated** pads a short label to 512 bytes.
* **Varied** uses 512 seeded alphanumeric bytes per row.

Another desk holds the first writer's entire history through closing, saved as one group. The new evidence from the second writer is missing. Compare two ways of obtaining the first writer's history. In **ready** cases an existing checked journal is available. In **build** cases both partial methods construct and validate it from the same supplied event records inside each trial, once before sending the inventory. Acquisition of those records is excluded. Inline never builds a cache. All methods begin with the same verified reviewer opening, publisher closing and independent target.

Run every case twice, once raw and once offering gzip level 6 with zero timestamp on each message separately. In the second run charge compression even if raw wins. Send gzip only if strictly smaller, and charge decompression every time it is received. This gives 48 cases.

## Three methods

1. **Inline** sends PWJ1 directly.
2. **List** uses the [previous partial helpers](../journal_partial/__init__.py) for inventory, response and receiver validation.
3. **Prefix** uses the journal methods for the same inventory and response with the checked prefix reader.

Count the request once and the response once, then model one lost acknowledgment by resending the exact retained response bytes. Both partial methods must produce identical inventory, PWC1 frame and PWB1 supplier packet. Charge the full supplier validation on both attempts. Verify the decoded bytes, saved events, boundaries, pin history and unchanged retry outside the timers. Stop on any mismatch. The host retains the original local journal, opening and target across the retry.

## Measurement and limits

Discard two warm-ups per case. Run all six method orders once per case, adjacent orders paired with their reverses. Each method occupies every position twice. Retain all six paired samples, integer medians rounded down and counts of strictly lower prefix times against each alternative. Record process CPU and elapsed nanoseconds for the first exchange, retry alone and both together, including any local construction. Also report construction separately. Exclude fixture preparation, network, storage, acknowledgments, transport headers, compression flags, authentication and watch evaluation.

For each payload and for the total with one retry, model the extra delay the prefix exchange can tolerate relative to inline at 10, 100 and 1,000 decimal Mbit/s. Use the median paired difference in elapsed nanoseconds (inline minus prefix) plus 8,000 times the byte difference (inline minus prefix) divided by the link rate in Mbit/s. A positive margin is the additional delay that would erase the modeled saving. A zero or negative margin leaves no delay budget. Assume sequential transfer, equal bandwidth in both directions and no overlap of processing and transit. An inventory that cannot ride an existing request may require another round trip. These projections do not measure real network delays.
