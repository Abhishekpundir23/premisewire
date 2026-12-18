# Can two independent review desks agree after a correction?

**The second check reduced stale reads from ten to one in 30 scripted attempts. It also withheld three reports while the desks agreed.** A producer that changes its mind after preparing its reply can still leave the recipient with an outdated answer. A separate withdrawal prevented that disclosure only when it reached the recipient in time.

## Which answers were still authorized at return?

A release assistant offers Mira a two-field review. She missed a recovery and the expiry of an earlier receipt. The correct historical values are `"supported"` and `false`. A new build or revoked grant can make the report unavailable even though the old observation stays true.

| Application | Returned | Stale at return | Wrong contents | Withheld | Withheld while aligned |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct local lookup | 22 | 10 | 0 | 8 | 0 |
| JSON offer and producer check | 10 | 1 | 0 | 20 | 3 |
| A2A artifact and producer check | 10 | 1 | 0 | 20 | 3 |

Each row covers the same 15 schedules and two attempts to open the report per schedule. **Stale** counts reports returned after either desk's authority changed. It is a subset of returned reports. **Wrong contents** means that a returned report differed from the independent [fixture answers](../delivery/__init__.py), including value type, field order and revision. A direct lookup uses only the local desk. Its ten stale reads were all valid under that desk's own policy. No remote check is needed if that is the intended policy.

- The desks agreed at return on 12 attempts. The exchange delivered nine of those. Two reads lost contact with the producer's confirmation service. A third received an old confirmation for a different probe. All three refusals were expected.
- On the other 18 attempts the desks no longer both authorized the report. The exchange withheld 17. In the remaining case the producer prepared a confirmation, published another build and only then returned the confirmation. The recipient disclosed the old report once and withheld it on the next attempt. Moving the same update to the recipient blocked both reads.
- Each encoding recorded 11 arrivals, including one after the producer changed during acceptance. The recipient then withheld the report on both read attempts. A separate recipient update during acceptance prevented the arrival. Both encodings recovered all eight lost receipts and recorded zero duplicate arrivals.

## How the comparison works

The [harness](./__init__.py) runs the producer in a spawned Python process. The parent plays the recipient. Both create their own [synthetic job histories](../../examples/review_tool_demo.py), local review files, random tickets and SQLite authority in independent temporary directories. Neither reads the other desk. A local pipe carries serialized payloads and test synchronization. This tests independent application state on one machine.

Each host independently supplies the identities, task, request, reviewer, intended fields and trusted publication. The fixture treats the peer at the other end of its pipe as authenticated. Each desk learns about a new build or permission change only through an explicit local update. The producer checks its publication, review and offer against a new probe. The recipient checks its own evidence and verifies the response, then checks its own desk again before committing an arrival or returning values. A successful read describes those observations. There is no atomic snapshot across the two databases.

Each schedule sends two offers, then tries to read twice. Most schedules repeat the original offer and discard the first receipt before the sender records it. Two schedules generate a superseded offer with the reverse field order and deliver it before or after the current offer. When the current offer goes first, the harness retains its receipt. The obsolete offer never earns one. An unavailable confirmation service can still leave the sender able to reconcile a receipt.

The study counts recipient rows directly and installs an insert trigger after the first successful arrival to detect a repeated write. It checks the final receipt independently after both reads. A recipient approval here is a local database entry. No display, external action or release is simulated. The direct reader runs against the local state after each scheduled exchange read. Its results had to match across the two encodings and are counted once.

## What crossed the pipe?

| Payload | Count per encoding | JSON bytes | A2A bytes |
| --- | ---: | ---: | ---: |
| Offer | 30 | 3,330 | 7,290 |
| Probe | 37 | 6,882 | 6,882 |
| Confirmation | 24 | 6,456 | 6,456 |
| Receipt | 19 | 2,166 | 2,166 |
| **Total** | **110** | **18,834** | **22,794** |

Each plain offer took 111 bytes. Wrapping the same structure as a [single-part A2A artifact](../../docs/review-exchange.md) took 243 bytes. The other messages use identical application formats. The additional 132 bytes per offer did not change an outcome. These are compact UTF-8 payload sizes, including repeats and discarded replies. They exclude authentication, transport framing, task setup, empty frames for absent responses and the harness summary. The experiment runs no A2A server. The direct lookup sends zero bytes between agents.

Both processes scanned messages for their local raw tickets, private directory name, configured route and request values, selected note and field names, and explicit answer markers. Neither found a match. The test preserves opaque identifiers and repeated messages can be linked. A marker scan cannot establish confidentiality.

## When does a withdrawal help?

We replayed just the producer races with a withdrawal on a second logical channel, using the same pipe to control the order. These runs are separate from the totals above. Each withdrawal took 116 bytes and its acknowledgement 115. The producer checked each acknowledgement against the original offer, request and route. A withdrawal recorded under a different task leaves the intended report readable, so the producer must reject that task’s acknowledgement. The recipient checked the historical receipt again at the end of every run.

| Withdrawal completed | Result with withdrawal | JSON bytes, control → withdrawal | A2A bytes, control → withdrawal |
| --- | --- | ---: | ---: |
| Before the acceptance confirmation returned | No late arrival and no receipt | 1,277 → 908 | 1,541 → 1,172 |
| Before the read confirmation returned | Zero stale reads, original receipt retained | 1,546 → 1,591 | 1,810 → 1,855 |
| After the first read returned | One stale read, second read withheld, original receipt retained | 1,546 → 1,591 | 1,810 → 1,855 |

The first case avoids two receipt transmissions and two later probes. In the other two, each withdrawal avoids one later probe. For the late case the producer waits for the recipient's read-complete signal before sending the withdrawal. The control for both read cases is the same original schedule. These orders are forced. They give no estimate of how often a real withdrawal will win the race.

## A different two-service workflow

Four separate [ReplyInbox handoffs](../../docs/handoff.md) sent a prepared notice twice over the pipe. Losing the first reply left one recipient write and one reconciled sender request, including after a correction following the first commit. Updating both desks before delivery prevented the write. Updating only the sender after preparing the notice left the recipient behind. It committed the queued decision once. The trial uses the unguarded inbox and deliberately replays an already issued notice. Its decision has no review fields. Each pair used 516 notice bytes plus 302 acknowledgement bytes for committed requests. These cases are outside the review counts.

## Reproduce

From the project root with Python 3.11–3.14, run the following command.

```sh
PYTHONPATH=src python3 -m experiments.exchange --details
```

The canonical output including the final LF had SHA-256 `fcda44a91c2ae140e405d1170ad7c6a2651f7741ad96bbaa614acd359eba6d59` across those four interpreters. In `details`, each two-character `receipts` or `reads` field records the first and second result in order. A `1` means that the call returned the requested object. The [regression checks](../../tests/test_exchange_study.py) cover both the successful cases and the observed freshness gap.
