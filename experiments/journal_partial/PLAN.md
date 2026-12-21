# Does the missing evidence cost less than sending everything?

This local plan precedes timing. Use the existing canonical JSON cursor, PWC1 publication frame and PWB1 evidence packet. Compare actual payloads against a PWJ1 update from the same opening. Neither the inventory nor the sender’s response supplies authority to accept the closing pin.

## Twenty matched cases

Two writers each start with one assertion. Add 4 or 32 events, split evenly between them. Alternate withdrawals and replacement assertions per writer. The reviewer saves each event separately. Use 16 or 512 ASCII evidence bytes per event. For each combination supply a checked local journal from another desk with one of five histories.

| Local history | New evidence available |
| --- | --- |
| Empty | None |
| Stale | First half of one writer’s new rows, a valid prefix covering a quarter of the update |
| One | All rows of one writer |
| Complete | Both writers through the closing events |
| Fork | One writer with a different final observation, valid locally but incompatible with the sender |

## Three delivery policies

1. **Inline** sends the PWJ1 update directly.
2. **Partial** sends the inventory and uses PWC1 plus the missing evidence. A complete cache needs no PWB1 packet.
3. **Choose** sends the same inventory and builds both candidate responses. Send the partial response only if it is strictly smaller than PWJ1. The request has already travelled. Count its cost even if it erases the saving.

Both inventory methods must refuse the fork. For this experiment the host separately authorizes a fresh inline delivery from the original opening to the trusted target. Use that response instead of an error payload and record the fallback. Never merge the competing evidence. An unexpected refusal, an accepted fork or a different saved history invalidates the run.

Count the inventory once and the complete response once. Also count the total with a lost acknowledgment and one identical response retransmission using the original local journal. Charge only bytes that cross the boundary. Exclude framing by an outer transport, acknowledgments, fixture setup, policy distribution, acquisition of existing local evidence and external authentication of pins. If the inventory can accompany a normal request, it adds bytes only. Otherwise a sender that could push immediately must first wait for the inventory exchange. Report byte savings separately from this potential delay.

## Local measurement

For each case discard two warm-ups, then keep twelve paired rounds. Use all six method orders twice with adjacent pairs in reverse order. Each method runs first, second and last four times. Record process CPU and elapsed nanoseconds for the initial exchange and the total including retry. Include inventory generation, sender validation and encoding, any discarded candidate or refused request, receiver application and retry checking. Verify both returned journals against the expected events, saves and pins outside the timers. Exclude storage, network delay and watch evaluation.

Retain raw samples, integer medians rounded down and counts of strict paired wins over inline. A saving requires fewer bytes for the stated delivery count. A timing win requires less time on the same round. No speed threshold determines correctness. These synthetic cases measure processing on one host.

### Should the receiver ask at all?

After a byte-only smoke check on four short updates and before running the complete timings, add one exploratory comparison. Keep the three original policies unchanged. Separately pair inline against a receiver that requests a partial response only if it can account for all possible message overhead from the advancing writers’ evidence alone. Charge 69 bytes for PWB1, 5 per declared writer, 32 per known writer and the exact inventory. The lower bound assumes a compatible sender. A competing prefix can still cost an unnecessary request.

Use the same cases, timings, two warm-ups and twelve measured rounds. Alternate which method goes first. Compare byte totals, compatible cases where the bound misses an opportunity, fallback cost and CPU against this separate inline baseline. Keep both timings separate. Do not select the better observation across runs.
