# Which agents still need a withdrawal after a restart?

**Both durable senders reached 21 of 22 affected tasks in two passes.** They tied on every delivery and read outcome. Seven reads returned a report after the producer learned of a change with on-demand checks alone. Adding either outbox reduced that count to two. A late withdrawal and a broken link each let one answer through. All three approaches also returned four stale reports after a change the producer never saw.

## One build and three recipients

A release assistant sends three reports to different agents. QA asks for the status in Brief. Packaging asks for the receipt in Audit but also binds the neighboring Brief ticket. Release asks for the same Audit field with a queue containing only Audit. If Mira loses access to Brief, both QA and Packaging need withdrawals. Release can still read its report. Confirming Audit or publishing a new build affects all three.

The [harness](./__init__.py) runs 12 schedules per policy with a fresh producer database, three independent recipient databases and separate local files. Each recipient accepts once, then tries to open its report twice. The issuing process calls `os._exit` immediately after the scheduled change commits, before sending any withdrawal. The unchanged and unobserved controls exit without a local update. The host opens the producer database again to dispatch any notices, starting each pass with a new queue object. It passes no earlier job list to the dispatcher.

| Policy | Known withdrawals recorded / required | Unnecessary cancellations | Stale reads after known changes | Stale reads after unseen change | Valid reads returned |
| --- | ---: | ---: | ---: | ---: | ---: |
| On-demand probe | 0 / 22 | 0 | 7 | 4 | 24 / 24 |
| Application outbox + probe | 21 / 22 | 0 | 2 | 4 | 24 / 24 |
| ReviewOutbox + probe | 21 / 22 | 0 | 2 | 4 | 24 / 24 |

Each policy had 72 reads, including 44 after known changes, four after an unobserved change and 24 with current permission. The key comes from the scripted change and each task’s original dependencies. The harness counts a withdrawal only when the intended recipient has recorded the exact route, request and offer. It checks the original arrival receipt and compares every returned value with the [expected typed fields](../delivery/__init__.py).

Delivery and access are distinct. The probe policy sends no withdrawals by design. It still withheld 37 of the 44 reads after known changes. Only the seven confirmations already in flight when Brief changed led to stale answers. In the unobserved control, the test key changes while both services retain their original permission records. No local sender can infer that correction.

## What the comparison isolates

All three policies use the same [offer, live confirmation and recipient checks](../../docs/review-exchange.md). The host runs the stateless confirmation handler separately from the issuing process. It reconstructs the producer inputs from local files for each call. The two durable senders share the same two-pass retry policy and withdrawal wire format.

- The [application outbox](./application.py) stores the original offer, route, publication digest and full ticket list in SQLite before sending. On each poll it scans unfinished offers and checks their saved tickets against the live authority. An unconfirmed ticket can become obsolete only once in these histories. This makes rescanning sufficient even if the issuer exits without recording a separate change event.
- [ReviewOutbox](../../src/premisewire/review_outbox.py) registers the watched note IDs at issuance. SQLite triggers enqueue affected offers in the same transaction that changes the authority. The worker reads pending withdrawals by sequence.

The application assumes immutable host files and a known schema. It uses no product outbox tables or triggers. This test shows no outcome advantage over a team maintaining such an application. A [separate local comparison](COST.md) measures registration, scan and correction cost. Maintenance effort, production throughput and end-to-end recovery time remain unknown.

## Which failures changed the outcome?

| Schedule | What happens after the issuer exits | Result with either durable policy |
| --- | --- | --- |
| `unchanged` | No update | All six reads succeed |
| `restart` | Brief revoked before any read | QA and Packaging stop, Release stays current |
| `in_flight` | Withdrawal overtakes the QA reply | No stale answer |
| `lost_ack` | QA records a withdrawal but its reply disappears | Only QA retries, leaving one withdrawal record |
| `lost_notice` | First QA notice disappears | Retry reaches QA in time |
| `reordered` | Packaging replies before QA | Both replies settle the right jobs without a retry |
| `misrouted` | Host pairs the authentic QA reply with the Packaging job | Rejected, then QA retries |
| `partition` | Both QA notices disappear | One stale QA answer, one job still pending |
| `late` | Host sends notices after QA opens its first report | One stale QA answer despite complete delivery |
| `unseen` | Only the external key revokes Brief | QA and Packaging both open twice |
| `confirmed` | Mira confirms Audit | All three withdrawals arrive |
| `published` | A fourth build replaces the publication | All three withdrawals arrive |

For the seven races from `in_flight` through `late`, QA requests the first read before the issuer changes Brief. The producer prepares its confirmation, then the issuer updates the permission and exits. The harness holds that confirmation while the host tries both delivery passes, except in `late` where it releases the confirmation first. A [separate test](../../tests/test_withdrawal_study.py) reconnects QA after the partition. Each durable sender recovers its single remaining job and records the third attempt's acknowledgement exactly once. That attempt is outside the table.

## Messaging cost

| Policy | Read probes / confirmations | Notices / acknowledgements | Control messages per affected task | Read bytes | Control bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| On-demand probe | 72 / 35 | 0 / 0 | 0 | 22,807 | 0 |
| Application outbox + probe | 36 / 35 | 26 / 23 | 2.23 | 16,111 | 5,661 |
| ReviewOutbox + probe | 36 / 35 | 26 / 23 | 2.23 | 16,111 | 5,661 |

The 49 control messages per durable policy include four retry notices and all lost payloads. The denominator is 22 tasks affected by a locally known change. Each notice uses 116 bytes and each acknowledgement 115. A recorded withdrawal prevents a further probe. Each durable policy exchanged 120 messages in all, compared with 107 for probes alone. The counts cover compact UTF-8 JSON after initial acceptance. A refusal with no confirmation contributes no response bytes. The harness excludes initial setup, synchronization, authentication, transport framing and error signaling.

These schedules deliberately force exact orderings on one machine. The host simulates authenticated routing and message loss. The experiment covers process exit after a committed update. It cannot establish live network reliability, resistance to power loss or expected customer incident rates.

## Reproduce

From the repository root, run either command with Python 3.11–3.14.

```sh
PYTHONPATH=src python3 -m experiments.withdrawals
PYTHONPATH=src python3 -m experiments.withdrawals --details
```

The second command emits canonical JSON. The SHA-256 including the final LF was `42d514d617c3853afd24365498a03e5cd7df99a839a8640376a038b5d031236d` on all four interpreters. The three positions in `affected`, `first`, `second` and `withdrawn` correspond to QA, Packaging and Release. A one indicates an affected task, a returned report for the respective read, or a recorded withdrawal. `known` is false only in the unobserved control.
