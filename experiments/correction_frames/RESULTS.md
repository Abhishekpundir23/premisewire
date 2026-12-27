# A smaller reply with the original route intact

The [PWS1 frame](../../docs/correction-frame.md) reduced traffic from **220,765 to 95,136 bytes** across 216 synthetic conversations with retries. This passed the planned 30% reduction against sending the complete JSON envelope. Both readers recovered every envelope byte for byte. The optional encoding uses more local processing and saves no space in the review database.

## Comparing the same deliveries

The [plan](PLAN.md) used 24 new histories, three menu paths and three lengths of conversation ID. Every column includes 49,965 bytes of opening menus. The first column sends all 288 actions once. The second includes 384 additional deliveries. Neither counts authentication, synchronization, transport framing or receipts.

| Transport | No retries, bytes | Scheduled retries, bytes |
| --- | ---: | ---: |
| JSON with conversation and stage | 123,165 | 220,765 |
| JSON reply with route provided separately | 90,357 | 144,213 |
| PWS1 with conversation and stage | 69,324 | 95,136 |
| Base64 of PWS1, accounting only | 76,269 | 111,341 |
| Binary body with entire header supplied separately, accounting only | 61,068 | 75,872 |

PWS1 saved **56.9%** against the JSON envelope and **34.0%** against bare JSON replies under the retry schedule. Without retries those savings were **43.7%** and **23.3%**. Repeating small messages makes compact encoding more valuable. Actual savings depend on the channel and retry frequency.

The separate-route control assumes the transport authenticates the conversation and stage together with the reply at no incremental cost. Its simulator explicitly compares transport metadata with the expected route. A bare reply cannot detect misdelivery by itself. The last row also assumes the channel supplies the protocol version and message boundaries. It shows the cost of keeping the complete PWS1 header. Neither diagnostic row is a separate supported protocol.

## Where size matters

| Conversation ID length | JSON, no retries | PWS1, no retries | JSON with retries | PWS1 with retries | Separate route with retries |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 39,263 | 21,316 | 69,344 | 27,468 | 48,008 |
| 16 | 40,415 | 22,468 | 72,130 | 30,252 | 48,106 |
| 48 | 43,487 | 25,540 | 79,291 | 37,416 | 48,099 |

The no-retry columns hold the action mix fixed. The extra 44 characters between the shortest and longest names cost 4,224 bytes across 96 actions in either encoding. The retry schedule rotates which messages repeat, so the payload mix varies slightly even with 224 deliveries at each width.

| Menu path | Deliveries | JSON with retries | PWS1 with retries | Separate route with retries |
| --- | ---: | ---: | ---: | ---: |
| Short | 168 | 56,734 | 25,465 | 37,638 |
| Full | 168 | 64,156 | 33,272 | 45,396 |
| Expanded | 336 | 99,875 | 36,399 | 61,179 |

Compare encodings **within each row**. The short path used None for four of 16 named targets absent from the shortlist at each ID width. The expanded path also sent Show all. These are different workflows. The scripted selections test transport, without measuring human comprehension or model accuracy.

## Correctness and retained state

Python and Node.js agreed on all 288 distinct action envelopes and binary frames. Each reader rejected a wrong destination, wrong stage, truncated frame and extra byte on each message. The Python queue consumed Node.js frames after decoding. Each transport recorded 216 decisions and 72 expansions, recognized all 384 retries after reopening, and refused 288 substitutions and 1,728 stale actions. Every sequence number and stored choice matched. A syntactically valid frame still needs authentication and verification against the original action, journal and live grant.

All three queues retained 49,965 menu bytes, 9,792 bytes of Show all replies and 19,677 display bytes. Each database grew from 20,480 to 159,744 bytes with SQLite 3.53.4 and 4,096-byte pages. Physical allocation depends on the implementation and filesystem. Reloading the canonical JSON keeps storage and review semantics unchanged.

## Local processing

The following times are microseconds per action. Each sample is the average for a batch of 288 actions. The table reports the median and 95th percentile across 30 measured batches after six warm-ups, with rotating order. This was one Apple M5. These figures exclude queue transactions, permission checks, process startup, rendering and networking.

| Adapter | Python 3.12.13 median | Python p95 | Node.js 26.5.0 median | Node.js p95 |
| --- | ---: | ---: | ---: | ---: |
| Check and forward JSON | 10.29 | 12.22 | 4.42 | 5.56 |
| Extract and restore a JSON reply | 18.99 | 23.12 | 8.51 | 10.71 |
| Pack and unpack PWS1 | 19.86 | 23.21 | 11.48 | 13.15 |

PWS1 saved bandwidth at a CPU cost in both runtimes. Keep JSON as the default. Use binary only on a channel where both peers agree on framing and byte savings justify the extra work. These measurements cannot predict end-to-end latency on a low-end PC.

## Reproduce

Use Python 3.11+ and Node.js 22+ from the checkout.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_frames --measure
python3 -m unittest discover -s tests -p 'test_correction_frame*.py'
node --test integrations/node/correction-frame.test.mjs
```

Omit `--measure` for the deterministic comparison. The [scorer](study.py) froze the plan, [histories](cases.json), readers, peer, timing code and previous queue study fingerprint locally on 27 December 2026 before scoring. The fingerprint was `a990202cd3759ef7c37d4f6ec74ecfd16371313004fe903b5fbed9f8e6ea77d1`. An independent calculation using the histories and fixed-width digest placeholders reproduced the byte counts overall, by path and by ID width. The materials are published together.
