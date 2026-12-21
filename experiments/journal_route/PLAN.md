# Choose before asking for records

Freeze this plan and the Python [selector](select.py) before viewing or measuring the 18 new histories. The previous [prefix study](../journal_prefix/RESULTS.md) found limited gains on small or compressible messages. This experiment asks if the **receiver** can tell when to request a partial handoff before seeing any reply. Do not tune on these cases. Keep inline delivery as the product default.

## Fixed rule

Use the receiver's verified opening and an existing, authorized second journal only. The host supplies an integer symmetric rate in decimal Mbit/s and the extra microseconds an inventory would cost. Never read the sender's closing history, target or a compression measurement to choose. Skip the request if the journal is unavailable or adds no records. Reject incompatible histories. A decision to ask carries exactly the canonical request to be sent. The inline decision emits no inventory.

1. For each additional local record split the evidence's UTF-8 bytes into full 64-byte blocks starting at offset zero. Ignore each short tail. Take the middle 16 bytes of each block, positions 24 through 39. Count each distinct sample once across all writers. Credit 32 bytes per distinct sample. The half-block credit discounts compressibility. A sample can miss variation elsewhere or overstate savings on repeated patterns.
2. Charge the exact uncompressed inventory size plus 69 bytes, five per declared writer and 32 per writer present in either local journal. This budgets for a possible PWB1 header and writer checkpoints.
3. Charge the ceiling of rate times (extra microseconds plus 150) divided by eight, in bytes. The 150 microseconds is a fixed allowance for local work. Both that allowance and the sampling weights are heuristics.
4. Request a partial delivery only if credit strictly exceeds both charges combined.

## Matched comparison

A separate author supplies 18 synthetic customer histories with two competing corrections each, including 16 ready journals and two unavailable ones. Test all four profiles formed by 10 and 100 Mbit/s and 0 and 2,000 microseconds of extra delay. Zero means the request can share an existing message. All conditions assume permission to share writer progress. Compare three strategies on each case and profile.

* **Inline** sends the complete PWJ1 update after the opening.
* **Ask** uses inventory, PWC1 and any PWB1 whenever the second journal is available. It sends inline when the journal is absent.
* **Choose** runs the fixed rule, then the selected path. Count time for selection, including inventory computation even if discarded.

Apply gzip level 6 with mtime zero separately to each nonempty message. Charge compression even if raw wins. Send the smaller version, preferring raw on ties. Decode all received messages. Measure process CPU and elapsed time across both endpoints from selection through acceptance at the approved target. Use local sleeps for the compressed or raw bytes actually sent at the chosen rate, one per nonempty direction, and an extra sleep for the specified request delay when positive and asking. Record actual waiting time. This is imposed delay with scheduler noise. It excludes real network stacks, connection overhead, common request traffic, authentication, storage, cache construction, acknowledgments, retry and watch evaluation.

Two warm-ups precede all six method permutations per case and profile. Each method runs in each position twice. Retain every timing. Verify received bytes and closing history outside timed regions. Stop on any unexpected result. For each case use the median of six paired elapsed differences against inline as the primary measure. Report positive savings counts, median paired saving across cases, worst regression and its case for each profile. Also report bytes, CPU, selection cost, misses and differences from asking. Avoid inferring customer outcomes or general speedups.

## Failure accounting

For each profile separately run the approved and competing handoffs. Compare exact wire bytes and selector outputs with an independent Node.js reader. Require an exact retry to add no saves. Reject the alternative under the approved pin before and after saving. Also stop after a sender refuses an incompatible request. Charge bytes already sent on the rejected or abandoned path, and report failures separately from timing. Never switch to an unchecked response or automatically retry a failed partial exchange inline. Do not treat an unavailable local journal as a failed transfer.
