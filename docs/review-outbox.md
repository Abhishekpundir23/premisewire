# Recover a sender’s withdrawals after a restart

A release team sends QA and Packaging reports from the same review queue. The build assistant revokes access to one note and crashes. When it comes back, it needs to tell **every recipient that relied on that queue** and leave unrelated work alone. A confirmation lost on the way back should cause a retry for just that recipient.

Use `ReviewOutbox` in the **producer's existing local v2 review database**. It returns the same JSON offer or A2A artifact as [ReviewExchange](review-exchange.md). The producer still uses `ReviewExchange.confirm` for every live check. The recipient continues to use `accept`, `read`, `withdraw` and `receipt`.

## Try it

From the checkout on macOS or Linux with Python 3.11 or newer, run the [two-recipient example](../examples/outbox_pipe.py) and open the offline replay in a browser.

```sh
PYTHONPATH=src python3 -m examples.outbox_pipe
PYTHONPATH=src python3 -m examples.withdrawal_demo > withdrawals.html
```

The example delivers to East and West, loses East’s reply and retries only East. East’s pending read is withheld. Both desks keep their arrival receipts. In the [three-recipient experiment](../experiments/withdrawals/RESULTS.md), try a lost acknowledgement, a broken connection and an unseen change. The [cost comparison](../experiments/withdrawals/COST.md) includes a conventional outbox with a single SQL query.

## A complete local retry

This example uses disposable databases. The host supplies the route and simulates an authenticated channel with a direct call. The peer never chooses its own identity or the producer's local sequence number.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire.review_exchange import ReviewExchange, verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox

def inputs(host):
    files = {k: host[k] for k in ("feed", "pending", "packets", "expected")}
    return dict(files, slots=[dict(id="audit", field="receipt_current")])

with TemporaryDirectory() as tmp:
    left, notes = _write_case(Path(tmp) / "sender", "mira")
    right, _ = _write_case(Path(tmp) / "receiver", "mira")
    route = dict(recipient="pack", task="job-7", case_id="reviewtool", reviewer="mira")
    source = ReviewExchange(left["database"], sender="build", **route)
    target = ReviewExchange(right["database"], sender="build", **route)
    box = ReviewOutbox(left["database"], sender="build")
    offer = box.issue("report", **route, **inputs(left))

    def confirm(probe):
        return source.confirm("report", probe, **inputs(left))

    arrival = target.accept("report", offer, confirm=confirm, **inputs(right))
    assert verify_exchange_receipt(offer, arrival)
    assert box.pending() == []

    # Brief belongs to the original queue even though only Audit was selected.
    _change("revoke", left, notes)
    job, = box.pending()
    assert all(job[k] == value for k, value in route.items())
    target.withdraw(job["request"], job["notice"])  # reply lost

    restarted = ReviewOutbox(left["database"], sender="build")
    retry, = restarted.pending()
    assert retry == job
    reply = target.withdraw(retry["request"], retry["notice"])
    recorded = restarted.acknowledge(retry["sequence"], reply, recipient="pack")
    assert recorded and restarted.pending() == []
    assert target.receipt("report") == arrival
```

## Operating the worker

1. Register each offer with `issue` **before transmission**. The producer first checks the agreement and the complete queue. It checks the tickets again while registering the offer. Either the correction wins and the stale offer cannot register, or the registration wins and the correction queues the notice. The method returns only after commit. Repeating the same live offer for the same sender, recipient and request is safe across encodings. A changed task or offer needs a new request. Keep request IDs unique across a receiving database.
2. Apply every local correction through the existing authority. A changed publication affects all outstanding offers for that case. A replaced ticket or confirmed display affects the offers bound to that reviewer, case and note, even if the note was outside the displayed fields. A repeat publication or an unchanged ticket creates no work. File errors can stop live checks but do not revoke a grant. Use the authority to revoke it. If the authority update fails, stop serving affected work and retry the correction. A failed transaction rolled back both the change and its notices.
3. Start each retry pass with `pending()`. Continue with `pending(after=last_sequence, limit=100)` until the page is short. A sequence is allocated when the withdrawal is queued. It is local to that database. The cursor is exclusive. Start over at zero on the next pass so that unanswered rows remain eligible. The response contains private routing metadata. Send only the `notice` over the previously authenticated control route. Resolve the intended recipient and request from trusted host configuration.
4. The receiver records the notice using `withdraw`, even if the original offer has yet to arrive. It can return the same acknowledgement after a duplicate. Give the sender `acknowledge(sequence, raw_reply, recipient=authenticated_peer)`. The producer checks the peer, task, case, reviewer, request and offer. A match returns `True` on first recording and `False` for a valid duplicate. Invalid replies raise `WireError`. Preserve the pending row on malformed replies, timeouts and transport failures.
5. The host schedules bounded retries with backoff and alerts on stuck recipients. Multiple workers can see the same pending row. A second delivery is safe because the recipient remembers the withdrawal and the producer verifies even a repeated acknowledgement. There is no built-in transport or timer. Continue checking with the producer before each read. If a change arrives too late, an earlier answer cannot be retracted.

## CLI

Use `premisewire outbox` with the following operations. The [pipe example](../examples/outbox_pipe.py) shows complete argument lists and how to combine them with `premisewire exchange`.

| Operation | Arguments after the operation | Result |
| --- | --- | --- |
| `issue` | `DATABASE --sender ID --recipient ID --task ID --request ID --case ID --reviewer ID --expected DIGEST --slots FILE --feed FILE --pending FILE --packets FILE [--encoding json\|a2a]` | Original offer |
| `pending` | `DATABASE --sender ID [--after N] [--limit N]` | Array of pending jobs ordered by sequence |
| `acknowledge` | `DATABASE --sender ID --recipient ID --sequence N --receipt FILE` | JSON `true` for a first acknowledgement, `false` for a verified repeat |

Check exit status before consuming stdout. A CLI error exits with status 2. Supply the original withdrawal acknowledgement bytes through `--receipt -` on stdin or a file. The maximum is 4,096 bytes. Sequences run from 1 through 9,007,199,254,740,991. Page size ranges from 1 to 100.

## Storage and limits

The first registered offer installs three tables and two triggers inside the producer database. The triggers run on updates from `ReviewDesk` and `RunObserver`, even in different processes. One affected offer creates one withdrawal regardless of later changes. The poller reads an index on sender and sequence. A writer can recover a rollback journal left by a crashed process. No transport call holds a database lock.

- `review_issues` keeps the original route, request, offer ID and a digest binding those fields. It never stores the report, raw tickets or file paths.
- `review_watches` links the issue to every bound note. A verified acknowledgement removes those links.
- `review_outbox` retains the withdrawal sequence, sender, issue and acknowledgement state. Keep completed rows and receiver records to recognize duplicates. There is no automatic pruning. Back up and protect all authority data, including triggers and routing metadata, against loss and rollback.

Only offers issued through this Python outbox are registered. Older offers, plain `ReviewExchange.offer` calls and standalone Node.js producers remain their hosts’ responsibility. The outbox tracks withdrawals. The host still owns initial offer delivery, receipt reconciliation and external effects. It cannot detect a change that the producer never received, authenticate a peer or establish a simultaneous snapshot across two machines.

The [Node.js recipient](review-receiver.md) can accept these offers, check a report and acknowledge withdrawals using the same messages as Python.
