# Send the missing evidence or send it all?

**Use inline delivery for short updates.** Without compression, asking about existing records saved bytes on eight of twenty first deliveries. When a reviewer already held half of 32 long records, the transfer fell from 16,580 to 8,548 bytes, a 48.4% reduction. For half of four short records it grew from 120 to 303 bytes. The partial path also used more CPU in both examples. [Compression](#check-compression-before-changing-the-delivery) reversed the first result.

## Does the reviewer still see the same thing?

The [shipment experiment](replay.py) starts with payment and a scan. A blocked loading bay then clears. If the receiving ramp saved both changes separately, it saw a conflict. If it saved them together, the recorded answer is no. A gap leaves the answer unknown. The warehouse stores its evidence together regardless of the ramp's publication history.

Three writers supply two, two and one event respectively. For each of the 18 possible combinations of warehouse prefix lengths, we tried the empty ramp, an opening after payment and scan, and an already current ramp. We repeated those 54 cases for each of the three publication histories. Both readers reproduced the same inventories, byte estimates, frames, missing evidence, final histories and exact retries in all 162 cases. Of those, 99 needed a second packet. The [Python tests](../../tests/test_journal_partial.py) and [JavaScript tests](../../integrations/node/journal-partial.test.mjs) also cover invalid deliveries.

## Count the request too

The [plan](PLAN.md) fixes two writers and four or 32 new events. The reviewer already has one older event per writer. A stale cache has the first half of one writer's new rows. One means all of that writer. A fork has the same length as one writer's history with an incompatible final observation. Each fork exercised here is refused at the sender. The test host then authorizes an independent inline response.

First-delivery bytes include the request plus one response. **Partial** always asks. **Choose** also asks, then the sender builds both responses and sends the smaller one. **Estimate** is a separate exploratory policy that uses the [receiver's lower bound](../../docs/journal-partial.md#estimate-before-sending) to decide whether to ask at all. A skip sends inline. The final column charges the request once and the partial policy's response twice after a lost acknowledgment.

| Updates | Evidence bytes per row | Cache | Inline | Partial | Choose | Estimate | Partial with retry |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 4 | 16 | empty | 120 | 265 | 122 | 120 | 528 |
| 4 | 16 | stale | 120 | 323 | 200 | 120 | 566 |
| 4 | 16 | one | 120 | 303 | 200 | 120 | 526 |
| 4 | 16 | complete | 120 | 199 | 199 | 120 | 239 |
| 4 | 16 | fork | 120 | 200 | 200 | 120 | 320 |
| 4 | 512 | empty | 2104 | 2249 | 2106 | 2104 | 4496 |
| 4 | 512 | stale | 2104 | 1811 | 1811 | 1811 | 3542 |
| 4 | 512 | one | 2104 | 1295 | 1295 | 1295 | 2510 |
| 4 | 512 | complete | 2104 | 199 | 199 | 199 | 239 |
| 4 | 512 | fork | 2104 | 2184 | 2184 | 2184 | 4288 |
| 32 | 16 | empty | 708 | 853 | 710 | 708 | 1704 |
| 32 | 16 | stale | 708 | 771 | 771 | 708 | 1462 |
| 32 | 16 | one | 708 | 612 | 612 | 612 | 1143 |
| 32 | 16 | complete | 708 | 229 | 229 | 229 | 297 |
| 32 | 16 | fork | 708 | 789 | 789 | 789 | 1497 |
| 32 | 512 | empty | 16580 | 16725 | 16582 | 16580 | 33448 |
| 32 | 512 | stale | 16580 | 12675 | 12675 | 12675 | 25270 |
| 32 | 512 | one | 16580 | 8548 | 8548 | 8548 | 17015 |
| 32 | 512 | complete | 16580 | 229 | 229 | 229 | 297 |
| 32 | 512 | fork | 16580 | 16661 | 16661 | 16661 | 33241 |

Choosing the smaller response still spent the inventory. For 32 short updates and stale evidence the response shrank, yet the 80-byte request brought the total to 771 bytes against 708 inline. Across all twenty cases, both Partial and Choose saved bytes eight times on first delivery and nine times with a retry. Four short updates with a complete cache cost 199 bytes against 120 inline, but 239 against 240 with a retry.

The exploratory Estimate kept all eight first-delivery savings, tied inline nine times and paid 80, 81 or 81 extra bytes on the three forks it tried. It skipped the fourth fork along with the other tiny transfers. It missed the one-byte opportunity on retry. This small grid cannot establish that Estimate always identifies a saving. In particular, it budgets a missing-evidence packet even when the receiver turns out to have everything.

## Processing cost

Median process CPU in microseconds for the first delivery when one writer's full history is available. Each timing includes sending and receiving. The final two columns are a separate paired run.

| Updates | Evidence bytes per row | Inline | Partial | Choose | Second inline | Estimate |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 16 | 43 | 109.5 | 60 | 41 | 44 |
| 4 | 512 | 53 | 130 | 134 | 52.5 | 133 |
| 32 | 16 | 293 | 483 | 490.5 | 294.5 | 494 |
| 32 | 512 | 357.5 | 619.5 | 635.5 | 353.5 | 625.5 |

Across the primary 240 paired rounds, Partial used less first-delivery CPU than inline 26 times and Choose did so 23 times. Estimate did so in 32 of its 240 rounds. In the 32-row, 512-byte case above, median elapsed time for the first delivery was 358.458 µs inline and 619.604 µs for Partial. Including retry it was 376.833 and 649.437 µs. These timings include validation, reconstructing the event cache and preparing messages, excluding network and storage. A request sent separately can introduce another network round trip.

This [prototype](./__init__.py) checks a combined event list when rows are missing. A [complete checked journal](../../docs/journal-cache.md) can avoid that work. This is a reason to test the cost of reusing just the confirmed writer prefixes before proposing new framing. The experiment does not justify a new wire format or a default change.

## Check compression before changing the delivery

The primary timings above use uncompressed messages. The long evidence strings repeat padding. In a separate [compression check](compression.py), we compared the same grid with a second grid that changes only the evidence text. The second uses deterministic varied alphanumeric rows of the same byte widths. Neither grid estimates how well a customer's logs compress.

Apply gzip level 6 to each nonempty message. Verify the decompressed bytes and keep the smaller payload for each inventory, journal frame, evidence packet and inline alternative. This optimistically excludes the cost of signalling compression. For 32 updates with 512-byte evidence and one writer available, the preferred route reversed.

| Text | Raw inline | Raw partial | Inline with gzip option | Partial with gzip option |
| --- | ---: | ---: | ---: | ---: |
| Repeated | 16,580 | 8,548 | 364 | 490 |
| Varied | 16,580 | 8,548 | 12,545 | 6,634 |

Partial won on first-delivery bytes in only two of the twenty repeated cases. Both had complete local evidence. It won seven times on the varied grid. As an optimistic check we also compressed the response parts together, assuming a free way to mark their boundary. Partial won two and eight times respectively. With one repeated response and separate messages, the counts were three and nine.

The receiver's bound applies **only to raw bytes and compatible prefixes**. In the repeated grid with compression the estimate policy saved bytes twice, tied nine times and lost nine times. A large local record can already be cheap to send inline. Measure compressed sizes on representative messages before investing in more protocol work. These are byte counts with zlib 1.2.12. Compression time and the cost of transport negotiation are unmeasured.

## Reproduce

From the private checkout with Node.js 22 or later and Python 3.11 or later, run the commands below. The first checks both readers. The second measures Python locally. The third compares the two evidence grids with compression.

```sh
PYTHONPATH=src python3 -m experiments.journal_partial > partial-study.json
PYTHONPATH=src python3 -m experiments.journal_partial.timing > partial-timing.json
PYTHONPATH=src python3 -m experiments.journal_partial.compression > partial-compression.json
```

The deterministic result including its final newline had SHA-256 `bb1a7ece6bb37fdb0eeb5f4ffc190c2f47c5d92f72ef5b64e1fe47f50c9e77c3`. The timing file for these tables had SHA-256 `c27c68d388e35353d6a2f48659ebd9385608987995e79282d6a87d0d1f213988`. Timings vary. The [local plan](PLAN.md) includes a supplement for the receiver estimate, added after a small byte check and before measuring the full grid. We used Python 3.12.13 on one Apple silicon Mac, two warm-ups and twelve measured rounds per case in each run. The cases are synthetic. There was no independent registration, live network or customer workload.
