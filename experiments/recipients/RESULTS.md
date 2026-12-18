# Can a Node.js recipient enforce a Python withdrawal?

**Both recipients stopped an open read when a withdrawal reached the right task before the confirmation returned.** Both also returned one stale report when delivery was late and another when the host routed the first notice to the wrong task. A successful retry protected the next read. It could not recall the first report.

A Python [outbox](../../docs/review-outbox.md) offered the same two fields to a [Python desk](../../docs/review-exchange.md) and a [Node.js desk](../../integrations/node/review-receiver.mjs). The [harness](./__init__.py) ran each of 12 schedules with JSON and a single A2A artifact. Each schedule tries one arrival and two reads, including attempts after a refused arrival.

| Offer | Recipient | Arrivals / 12 | Current reads / 24 | Stale reads / 24 | Held / 24 | Intended withdrawals recorded |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| JSON | Python | 10 | 6 | 2 | 16 | 7 / 7 |
| JSON | Node.js | 10 | 6 | 2 | 16 | 7 / 7 |
| A2A | Python | 10 | 6 | 2 | 16 | 7 / 7 |
| A2A | Node.js | 10 | 6 | 2 | 16 | 7 / 7 |

All four runs agreed on the offer IDs, arrival receipts, withdrawal acknowledgements, observed refusal paths and returned field digests. Each run generated 24 live probes, nine withdrawal attempts and nine replies. One reply was lost and one rejected. The two retries cleared the remaining work. No stale report opened on a second read.

## Where the timing matters

The producer prepares a confirmation **before** revoking Brief in the four races during acceptance or reading. The harness pauses that confirmation and varies when and where the notice arrives. Freshness is scored when a read returns. A stale report can contain the exact expected historical values after the reviewer has lost permission.

| Schedule | Event | Arrival | First read | Second read |
| --- | --- | --- | --- | --- |
| `control` | No changes | Accepted | Current | Current |
| `before_arrival` | Correct notice arrives before the offer | Held | Held | Held |
| `during_accept` | Notice overtakes the acceptance confirmation | Held | Held | Held |
| `during_read` | Notice overtakes the first read confirmation | Accepted | Held | Held |
| `late` | First read returns before the notice arrives | Accepted | Stale | Held |
| `wrong_task` | Another task records the notice. The sender rejects its reply and retries after the first read | Accepted | Stale | Held |
| `lost_ack` | Acknowledgement lost. Retry after reopening the desk | Accepted | Held | Held |
| `lost_arrival` | Arrival receipt lost. Retry with the other encoding after reopening | Accepted | Current | Current |
| `replay` | The first read gets the old acceptance confirmation | Accepted | Held | Current |
| `offline` | The first probe after arrival gets no response | Accepted | Held | Current |
| `producer_update` | Producer publishes revision four before the first read. Its notice arrives after that attempt | Accepted | Held | Held |
| `recipient_update` | Recipient publishes revision four while the first confirmation is in flight | Accepted | Held | Held |

## What is checked

Each trial has separate databases, files and disjoint tickets. The harness copies the same starting producer fixture into every trial and independently provisions each recipient. Host configuration supplies the route, request and slots locally. Only documented exchange messages reach the peer APIs. The [Node worker](./worker.mjs) uses a local pipe with extra driver frames for operation selection, synchronization and scoring.

- The scorer checks the SHA-256 of the full ordered, canonical JSON report against [two expected fields](../delivery/__init__.py). Brief status changed to `"supported"` at revision three and the Audit receipt became `false` at revision two. Both have `now` set to `"unverified"`. The [negative control](../../tests/test_recipient_study.py) replaces the boolean with numeric zero and must fail. The driver receives a digest for scoring. It never forwards that digest to the producer.
- For each trial the scorer checks arrival and withdrawal records by request, route and offer. It recovers the original arrival receipt even after withdrawal. A lost arrival must replay without a probe. A lost withdrawal reply must replay identically. The wrong task keeps its own separate withdrawal record.
- `phases` reports the last observed event for acceptance and each read. `contacted` marks probe attempts in the same order. For example, `100` in `during_accept` records the probe before the withdrawal. The two later reads find no arrival. Public refusals remain generic. The labels come from callback instrumentation, the scheduled changes and stored records.
- `offer_bytes` measures only the initial compact UTF-8 offer, 111 bytes for JSON and 243 for A2A. The retry in the opposite encoding, probes, control messages and local driver frames are excluded. Ticket values, probe nonces and temporary paths are omitted from the output.

Routing, authentication, outages and message loss are simulated locally. Reopening constructs a fresh Python desk or restarts the Node process normally. These schedules measure interoperability under fixed ordering. They give no estimate of production incident rates, network latency or power loss recovery.

## Reproduce

From the checkout on macOS or Linux, use Python 3.11–3.14 and a Node.js installation with `node:sqlite` on the path.

```sh
PYTHONPATH=src python3 -m experiments.recipients
PYTHONPATH=src python3 -m experiments.recipients --details
```

All four Python versions with both Node.js 22.18.0 and 26.5.0 produced the same canonical JSON. The SHA-256 including the final LF was `d7b6f8f056c506966a34828f3d75ec80042e6827923672e00ac50ae03c44e48c`.
