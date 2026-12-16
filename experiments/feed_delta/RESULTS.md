# When does sending only missing observations pay off?

Across 31 short delivery schedules, sending a checked suffix saved **19.2% of uncompressed bytes** compared with sending the complete history. After compression the saving shrank to **0.8%**. On a single history of 64 passing attempts, the compressed saving grew to **91.8%**. Losing the receiver before the last update of a three-attempt run made the suffix approach 23.8% more expensive after compression.

Choose the complete feed for a first delivery or a missing cache. A checked suffix is useful when a receiver can retain its verified evidence across many updates. If a trustworthy source position and a current snapshot are sufficient, that simpler method cost less on these fixtures. It could not tell whether the source contradicted a previously accepted observation.

## Short histories

The [replay](./__init__.py) reused all [31 schedules](../observer/RESULTS.md). Each method paid for 31 opening transfers and 89 subsequent deliveries. Every message, including a reply, was encoded as canonical UTF-8 JSON. Each compressed message used a separate gzip stream at level 6.

| Method | Payload bytes | Reply bytes | Total bytes | Payload gzip | Reply gzip | Total gzip |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Complete feed | 192,966 | 13,072 | 206,038 | 81,027 | 13,688 | 94,715 |
| Ranked snapshot | 119,136 | 13,072 | 132,208 | 67,120 | 13,688 | 80,808 |
| Checked suffix | 144,383 | 22,192 | 166,575 | 75,092 | 18,872 | 93,964 |

Compressed suffixes saved 5,935 payload bytes. Their larger acknowledgements cost an additional 5,184 bytes, leaving a net saving of **751 bytes**. The compressed exchange was smaller than the complete feed in 17 schedules and larger in 14. Repeating the same receipt or making progress within one attempt gave gzip many repeated fields to compress in the complete feed.

All three methods held the correct publication after all 120 deliveries. They needed no extra requests. Two schedules hid a final rerun from the collector and every reader. In those schedules, all three methods held the highest delivered position but missed the final source change.

## Recovery and contradictions

The following cases are separate from the 31 schedules. The first four use the same passing, failing and passing sequence from synthetic run 08. Each cell gives the total bytes in both directions, first raw and then compressed.

| Situation | Complete feed | Ranked snapshot | Checked suffix |
| --- | ---: | ---: | ---: |
| Stale acknowledgement | 6,228 / 2,810 | 3,501 / 2,105 | 4,798 / 2,578 |
| Receiver lost before position 3 | 6,228 / 2,810 | 3,501 / 2,105 | 6,858 / 3,480 |
| Same final fingerprint, different history | 8,297 / 3,730 | 4,670 / 2,806 | 6,038 / 3,319 |
| Conflicting advance from position 2 | 5,308 / 2,562 | 3,501 / 2,105 | 3,802 / 2,277 |
| 64 consecutive passing attempts | 2,541,453 / 677,713 | 94,143 / 49,861 | 104,168 / 55,873 |

- **Stale acknowledgement.** The receiver acknowledged the failure at position 2. The sender used the older acknowledgement for position 1. The suffix resent positions 2 and 3. The receiver checked the overlap and advanced without a second request.
- **Receiver loss.** The cache and SQLite file disappeared after position 2. The sender used its latest acknowledgement. The receiver could not use that suffix. The final exchange cost 636 compressed bytes for the failed packet, 97 for the request, 1,052 for the complete retry and 159 for the acknowledgement. This was the only extra request in the study. All three methods restored the correct head. Recovery assumes that the host independently authorized the complete replacement history. A new receiver cannot check a missing branch or recover old questions.
- **Same final fingerprint.** After position 3, the sender delivered a separately pinned history in which an outage replaced the failure at position 2. Both histories ended at exactly the same passing capture. The complete feed and suffix rejected the fork. The ranked reader reported a duplicate and left the right publication in place.
- **Conflicting advance.** The sender delivered that conflicting history when the receiver still held the failure at position 2. The complete feed and suffix kept the failure pending reconciliation. The ranked reader advanced to position 3, the single incorrect publication in the study. Its packet could establish a later position but had no way to express the contradictory middle observation.
- **Long sequence.** Each of the 64 attempts supplied new IDs for four passing jobs. The sender used the latest acknowledgement each time. The suffix carried one new capture after each preceding position. The complete feed resent 2,080 captures in total. All methods reached position 64 without a retry.

## Accounting rules

- **Complete feed** sends a [validated history](../../docs/observer.md) at every delivery. **Ranked snapshot** sends a position, one selected capture or an outage, the case, format and digest. Its receiver checks the snapshot and retains the highest trusted position. Both reply with the current case, revision and fingerprint.
- **Checked suffix** starts with the complete feed. The receiver also includes the accepted history digest in its acknowledgement. The sender checks that acknowledgement against its own history. For the shuffled schedules, every later position was prepared against the opening acknowledgement before delivery. A repeat of the opening packet reuses the original complete feed. Both fork tests also use the common opening acknowledgement.
- The experiment gives each reader an authorized digest independently of the packet. It counts each payload, acknowledgement, conflict response, full-feed request and retry exactly once. The same external authorization channel, transport headers, local storage, validation time and user conversations are outside these byte counts.
- The reference position is the greatest compatible position delivered so far. A conflicting branch must leave the last accepted publication in place. The study checks the stored fingerprint at each position and the reconstructed cache against the durable observer head. An undetected fork and an incorrect publication are separate outcomes. An unseen source change is recorded separately from both.
- These are synthetic schedules. They do not estimate the frequency of loss, conflicts or delayed packets in real deployments. The [regression tests](../../tests/test_feed_delta_study.py) check raw lengths, recovery messages and the long-run compression advantage. Compressed lengths can vary with the zlib build.

## Replay offline

From the checkout, use Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.feed_delta
PYTHONPATH=src python3 -m experiments.feed_delta --details > feed-delta.json
```

The detailed report includes the expected positions, actual decisions and individual message sizes. The local SHA-256 of that JSON including its final LF was `66bacb8508cc320748e934a34f78c4002fa9c988c489416d90cdf7cb09a07d1f` on Python 3.11 through 3.14 with zlib 1.2.12.
