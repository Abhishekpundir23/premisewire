# Save several correction replies together

When a host already has several replies, it can save them in one local
transaction and release the inputs together. If the [outbox](correction-outbox.md)
has room for only part of the group, it saves none of them. A host that loses
the return value can compare its exact packets with the retained rows before
starting delivery.

**The transaction covers the sender's local save.** Each reply still needs
independent authorization and a committed review receipt. One caller can
lose permission while the others proceed.

## Try a lost result

The [demo](../examples/correction_batch_demo.py) prepares two fictional map
reviews in temporary databases. Atlas and Birch each select a claim. The
sender saves both, loses the result, closes and checks the outbox on restart.

```sh
export PYTHONPATH=src
python3 -m examples.correction_batch_demo
```

```text
Atlas chose East. Birch chose West. Saving both replies together.
Save result lost. Reopening the outbox.
Both replies are ready. No need to send the batch again.
Atlas    recorded    entry 1
Birch    recorded    entry 2
Outstanding replies    0
```

Add `--scenario revoked` to withdraw Birch's permission after the save.
Atlas still gets a receipt. Birch stays denied in the outbox. The demo exits
with status 2 and removes its temporary files.

## Check a group before sending

Use one trusted owner thread and a persistent directory for a real outbox.
The host must authenticate callers, bind each key permanently to its
original choice, retain these bindings separately and reopen the same
review database. Unpack [PWS1 frames](correction-frame.md) with their
authenticated routes first. The outbox holds private canonical submission
bytes. Protect its database, side files and backups.

This runnable example keeps the first sender from dispatching anything
before the restart. The original input source can supply both entries again.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

with TemporaryDirectory() as folder:
    root = Path(folder)
    path = root / "replies.sqlite"
    queue = pw.CorrectionQueue.create(root / "review.sqlite")
    originals = {
        ("atlas", "pick"): prepare(queue, Reader(), "east", "qa:4"),
        ("birch", "pick"): prepare(queue, Reader(), "west", "qa:5"),
    }

    def authorize(caller, action, packet):
        return originals.get((caller, action)) == packet

    entries = [
        pw.OutboxEntry(packet, caller=caller, action=action)
        for (caller, action), packet in originals.items()
    ]
    with pw.CorrectionOutbox.create(path, authorize, capacity=4) as sender:
        pw.enqueue_corrections(sender, entries)  # Simulate losing the result.

    with pw.CorrectionOutbox(path, authorize) as sender:
        saved = pw.retained_corrections(sender, entries)
        if saved is None:
            print("Check the original save and delivery history.")
        else:
            for item in saved:
                print(item.caller, item.action, item.status)
```

The example prints `atlas pick ready` and `birch pick ready`. To deliver the
saved entries, [pump the sender](correction-outbox.md#connect-the-sender)
with the original reviewer. Supply live permission and journal lookups in the
host. Never derive the intended choice from a received packet.

## Interpret the result

Pass a built-in list or tuple of 1–64 `OutboxEntry` records. The group must
fit the configured total capacity, even when the outbox is empty. Each
caller and action is a name matching `[a-z][a-z0-9_-]{0,47}`. Each packet
must be a canonical submission of at most 1,024 bytes. Construction stores
the values. Both operations validate them.

| `enqueue_corrections(box, entries)` | What the host should do |
| --- | --- |
| `True` | All entries committed in input order. Release the intake copy. Preserve the independent action bindings. |
| `False` | Free space was insufficient. Retain every input, handle pending work and retry when space opens. |
| `WireError` on invalid input or a retained key | Correct or reconcile the group. No prefix was saved. |
| Storage error or lost response | Stop delivery and inspect the original stores before attempting another save. |

A caller and action pair can occur only once and cannot already be retained
in any state. Two callers may use the same action name. A malformed group,
a group larger than the total capacity or a key conflict raises `WireError`
even when the outbox is full. Enqueue never changes permissions or sends
a reply. A later failure of any insert rolls back that whole save.

`retained_corrections(box, entries)` compares the original keys and every
packet byte. It returns a tuple of `CorrectionDelivery` states in the
requested order, `None` if all are absent, or raises `WireError` on a
partial match or changed packet. It never returns the stored packet bytes,
retries a delivery or resets a denial. It checks current membership only.
Matching entries could have been saved by separate calls.

After a lost save result, check before calling `pump`. Only retry an absent
group when the host can establish that no delivery or removal could have
occurred and the input bindings are still valid. After delivery begins, a
confirmed row may already be gone. In that case reconcile each action
against the [review log](correction-queue.md) and follow the
[recovery rules](correction-outbox.md#restart-and-reconcile) for held rows.

## Decide how much to save per pass

Take replies that are already waiting. Waiting to assemble a larger group
adds delay for the first caller. A large save can also postpone the first
review. Track both time until durable storage and time until confirmation
under your own arrival pattern. The [comparison](../experiments/correction_batch/RESULTS.md)
measures these separately.
