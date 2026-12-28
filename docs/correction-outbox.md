# Deliver a correction when the reviewer is busy

A busy [receiver](correction-receiver.md) has accepted nothing. A lost
confirmation is different. The reviewer might already have saved the answer.
`CorrectionOutbox` keeps each submission in a local SQLite file, retries an
explicit busy response and holds uncertain deliveries for review.

## Try a lost receipt

The [offline demo](../examples/correction_outbox_demo.py) uses two temporary
databases. Atlas occupies the only receiver slot. Birch saves its reply and
tries again when Atlas finishes. The reviewer commits Birch's answer just
before the sender closes without collecting the result.

```sh
export PYTHONPATH=src
python3 -m examples.correction_outbox_demo
```

```text
Atlas is in service. Birch saved its reply in the outbox.
Reviewer busy. Birch will retry.
Birch missed its receipt. Reopening the outbox.
Birch    uncertain
Birch    duplicate    entry 2
Outstanding replies    0
```

Add `--scenario revoked` to withdraw Birch's permission during the wait.
The second authorization check stops the delivery. The demo reports `denied`,
leaves only Atlas in the review log and exits with status 2.

## Connect the sender

The host authenticates the caller and binds a unique action key to the exact
packet, conversation, stage, writer, request, choice and original review
database. Retain that binding separately across restarts. Never recycle a key
or infer the intended answer from an incoming packet. Use canonical
[submission bytes](correction-queue.md) and caller and action names matching
`[a-z][a-z0-9_-]{0,47}`.

This example uses a fictional selection and a single sender. In an application,
call `pump` periodically from one owner thread and handle each update. The
receiver checks permissions again when the writer serves the action.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

with TemporaryDirectory() as folder:
    root = Path(folder)
    queue = pw.CorrectionQueue.create(root / "review.sqlite")
    desk = Reader()
    original = prepare(queue, desk, "map-a", "qa:4")
    allowed = {("birch", "pick"): original}

    def authorize(caller, key, packet):
        return allowed.get((caller, key)) == packet

    def resolve(caller, key):
        if (caller, key) not in allowed:
            return None
        return pw.CorrectionAction(
            desk.current, REQUEST, "qa:4", conversation="map-a",
            stage="expanded", writer="qa", latest=desk.latest,
        )

    with (
        pw.CorrectionOutbox.create(root / "send.sqlite", authorize) as box,
        pw.CorrectionReceiver(queue, resolve) as receiver,
    ):
        if not box.enqueue(original, caller="birch", action="pick"):
            raise RuntimeError("Keep the original until there is space")
        deadline = monotonic() + 10
        while box.pending:
            if monotonic() >= deadline:
                raise TimeoutError("Check the saved action before retrying")
            for update in box.pump(receiver):
                if update.status == "confirmed":
                    print(update.receipt["outcome"], update.receipt["sequence"])
                elif update.status in ("denied", "uncertain"):
                    raise RuntimeError("Hold this delivery for review")
            sleep(0.001)
```

If several replies are already waiting, the [group save](correction-batch.md)
can commit them together. A host that loses the result can check the exact
packets after restart before it begins delivery.

## Track one action

`enqueue` returns `True` after saving the packet. `False` means the outbox
was full and the host must retain the input. Repeated keys already in the
outbox raise `WireError`. The default capacity is 64 retained rows. Choose
1–65,536 at creation, taking storage and per-pass work into account.

`pump(receiver)` first collects completed tickets, then attempts eligible
work. It returns a tuple of `CorrectionUpdate` values. A newly admitted ticket
can be confirmed on a later pass. Only `confirmed` has a receipt and the
ticket's local `admitted_ns` and `finished_ns` timestamps. These use
`perf_counter_ns` and exclude sender work outside the receiver.

| Update | Retained state | Host action |
| --- | --- | --- |
| `busy` | `ready` | Keep pumping. The receiver had no space. |
| `pending` | `pending` | Wait for collection. A timeout cannot cancel a decision. |
| `confirmed` | Removed | Use the verified receipt. A Show all receipt has no decision sequence. |
| `denied` | `denied` | Stop. Check the host's permission or callback failure. |
| `uncertain` | `uncertain` | Reconcile the action with the original reviewer. |

The synchronous `authorize(caller, action, packet)` callback must return
literal `True` for every attempt. Exceptions and other values stop the
action. Keep callbacks short and avoid re-entering the sender. A receiver
refusal, including a changed grant, leaves the outcome uncertain because
a previous attempt may have committed. Only busy schedules another attempt.

`box.items()` returns caller, action and state in insertion order without
packet bytes. `box.pending` counts all retained rows, including held ones.
Route held work to review so that it cannot fill the outbox indefinitely.
Other ready actions can proceed, including later actions from the same caller.
The host must sequence dependent actions itself when using this pump.
For shared dependencies, the [ordered driver](correction-turns.md) checks
conversation and group order before sending and can optionally advance
independent follow-ups. Choose one driver for the whole outbox.

## Choose a retry policy

- `fair` is the default. It rotates successful callers behind waiting callers
  and limits this sender to one outstanding ticket per caller. It uses the
  same delays as `backoff` after busy.
- `backoff` waits at least 1, 2, 4, 8 and then 16 ms after successive busy
  responses. Later ready actions of that caller wait behind the busy one.
- `immediate` tries again on the next pass. Avoid a tight polling loop.

The sender has no background thread. A pass scans ready rows and may wait
for local storage or callbacks. The [timing comparison](../experiments/correction_outbox/RESULTS.md)
uses 64 rows. Test your own workload before increasing the limit.

## Restart and reconcile

Close both objects deliberately. Closing the outbox releases its exclusive
file lock and drops ticket handles. The receiver drains separately. Reopen
with `pw.CorrectionOutbox(path, authorize, policy="fair")` and the same review
database. The saved capacity persists. Retry timers and rotation order reset.

1. Inspect `items()`. Uncollected tickets reopen as `uncertain`. The sender
   records that state before calling either the authorizer or receiver, so
   some held actions may never have reached the reviewer.
2. Check the original binding, current authorization and [review log](correction-queue.md).
   If a repeat is appropriate, call `box.recover(caller="birch", action="pick")`
   on an uncertain row. The next attempt uses the exact saved bytes and
   rechecks authorization. A matching decision returns its original sequence.
3. After resolving a denied or uncertain action, the host may remove the row
   with `box.discard(caller="birch", action="pick")`. Discard cannot undo or
   cancel reviewer work. A denied row cannot be recovered automatically or
   through `recover`.

Each confirmed batch is removed in one local transaction. A process can still
die between deleting rows and delivering updates to the application. Treat
the review database as authoritative. On a storage error, stop, inspect both
stores and reconcile with the original host bindings before resuming. There
is no atomic transaction spanning the two files and the application.

Use a trusted private directory on local storage. The outbox holds unencrypted
packets and identifiers. Protect side files and backups too. Use one owner
process and thread per file. Close before forking, moving or replacing files.
Keep private databases and actual replies out of version control.
