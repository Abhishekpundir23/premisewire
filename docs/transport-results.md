# What does a handoff cost?

For one new observation in a four-writer stream, the binary frame took **244 bytes**. The receiver sent **327 bytes** of context to request it. The combined 571 bytes compare with 674 for a compact JSON tuple format and 1,028 for a canonical JSON packet.

Batching had a larger effect than changing the frame format. With the same 48 observations and four writers, PWB1 took 26,218 bytes across 48 exchanges, 3,124 across four and 1,504 in one. Batching delays visibility of intermediate observations. Pick a batch size that still delivers corrections on time.

## Reproduce

Run from the repository root. The second command prints the underlying forward byte counts with the cursor cost in its own field.

```sh
PYTHONPATH=src python3 experiments/transport.py
PYTHONPATH=src python3 experiments/transport.py --json
```

The [experiment](../experiments/transport.py) uses synthetic fixtures and the bundled release example. Each method starts each transfer at the same validated reference prefix. After every transfer the experiment checks all event fields, the policy and the final history digest. It also decompresses each gzip frame and compares the original bytes. An inconsistency stops the run.

## What is counted

All counts are bytes of application data. The **Cursor** column is the sum of canonical UTF-8 JSON checkpoints sent from receiver to sender. An empty receiver starts without one. The first table excludes this column from method totals. The second adds it exactly once to every incremental method, including gzip variants. Full source replay needs no cursor. Excluded costs include initial policy distribution for incremental methods, connection setup, request headers and acknowledgments.

- **JSON** uses the production packet in compact, sorted UTF-8 JSON.
- **Tuple** is an experimental JSON baseline with the same checkpoint, policy and final digest checks. It encodes hashes as unpadded base64url, agents and atoms as integer indices and retractions as sequence references. Predecessor hashes and per-writer sequence numbers are reconstructed. This baseline is local to the experiment.
- **PWB1** uses the production binary packet. It shares a policy with the receiver, groups events by writer and sends evidence as UTF-8.
- **Source** resends the complete rendered document at each step, including its policy. The receiver parses it from scratch. Source replay lacks the frame's explicit reference digest and negotiated prefix, so it measures a simpler delivery contract.
- **.gz** compresses each forward payload independently with gzip level 9 and a zero timestamp. There is no shared compression dictionary. Compressed sizes may vary with the runtime and zlib build.

## Workloads

Events show the receiver's initial and final counts. A warm start excludes earlier traffic. **Tiny** contains a two-character observation. **Release** uses the seven bundled events. **Unicode notes** repeats a Hindi and Chinese support note with eight distinct case numbers. **Mixed** interleaves four testing agents with positive reports, negative reports and corrections. Its multiplier is the maximum events per send. **Mixed +1** and **No change** use warm prefixes of that same stream. **Content IDs** uses 48 distinct SHA-256 artifact references from one writer, with a separate final-event transfer.

## Measurements

Python 3.12.13, zlib 1.2.12

### Forward bytes

| Workload | Events | Sends | Cursor | JSON | JSON.gz | Tuple | Tuple.gz | PWB1 | PWB1.gz | Source | Source.gz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiny | 0→1 | 1 | 0 | 340 | 226 | 114 | 133 | 80 | 99 | 35 | 53 |
| Release | 0→7 | 1 | 0 | 1491 | 572 | 401 | 301 | 346 | 308 | 720 | 335 |
| Unicode notes | 0→8 | 1 | 0 | 6551 | 1086 | 5319 | 624 | 5250 | 596 | 5378 | 571 |
| Mixed × 48 | 0→48 | 1 | 0 | 8760 | 2454 | 1784 | 398 | 1504 | 409 | 2575 | 435 |
| Mixed × 12 | 0→48 | 4 | 969 | 10320 | 3509 | 2714 | 1516 | 2155 | 1412 | 6563 | 1298 |
| Mixed × 1 | 0→48 | 48 | 14737 | 32756 | 20555 | 16080 | 14367 | 11481 | 12585 | 65202 | 13666 |
| Mixed +1 | 47→48 | 1 | 327 | 701 | 438 | 347 | 308 | 244 | 267 | 2575 | 435 |
| No change | 48→48 | 1 | 327 | 525 | 356 | 315 | 280 | 217 | 240 | 2575 | 435 |
| Content IDs | 0→48 | 1 | 0 | 11086 | 4195 | 3943 | 2037 | 3674 | 2028 | 4836 | 2103 |
| Content ID +1 | 47→48 | 1 | 81 | 505 | 326 | 235 | 225 | 181 | 204 | 4836 | 2103 |

### Bytes in both directions

| Workload | Events | Sends | Cursor | JSON | JSON.gz | Tuple | Tuple.gz | PWB1 | PWB1.gz | Source | Source.gz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiny | 0→1 | 1 | 0 | 340 | 226 | 114 | 133 | 80 | 99 | 35 | 53 |
| Release | 0→7 | 1 | 0 | 1491 | 572 | 401 | 301 | 346 | 308 | 720 | 335 |
| Unicode notes | 0→8 | 1 | 0 | 6551 | 1086 | 5319 | 624 | 5250 | 596 | 5378 | 571 |
| Mixed × 48 | 0→48 | 1 | 0 | 8760 | 2454 | 1784 | 398 | 1504 | 409 | 2575 | 435 |
| Mixed × 12 | 0→48 | 4 | 969 | 11289 | 4478 | 3683 | 2485 | 3124 | 2381 | 6563 | 1298 |
| Mixed × 1 | 0→48 | 48 | 14737 | 47493 | 35292 | 30817 | 29104 | 26218 | 27322 | 65202 | 13666 |
| Mixed +1 | 47→48 | 1 | 327 | 1028 | 765 | 674 | 635 | 571 | 594 | 2575 | 435 |
| No change | 48→48 | 1 | 327 | 852 | 683 | 642 | 607 | 544 | 567 | 2575 | 435 |
| Content IDs | 0→48 | 1 | 0 | 11086 | 4195 | 3943 | 2037 | 3674 | 2028 | 4836 | 2103 |
| Content ID +1 | 47→48 | 1 | 81 | 586 | 407 | 316 | 306 | 262 | 285 | 4836 | 2103 |

## Choosing a representation

Raw PWB1 was smaller than either uncompressed JSON representation in all ten fixtures. Compression added 23 bytes to the 244-byte mixed update. With four active writers, the reverse cursor alone exceeded that binary frame and the one for a no-change check.

For bulk transfers, measure compression on real evidence before choosing a format. Gzipped tuples beat gzipped binary for the full mixed batch by 11 bytes. Gzipped canonical JSON took 1,086 bytes for the repeated multilingual notes against 5,250 for raw binary. Once both directions were counted, compressed source replay was the smallest in the multilingual case and in several high-frequency exchanges. The 35-byte tiny source was smaller than any framed alternative.

These results cover payload sizes for the listed examples. They do not establish throughput, CPU cost, model quality, token savings, production traffic patterns or customer savings.
