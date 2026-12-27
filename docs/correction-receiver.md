# Keep one local reviewer responsive during a backlog

A `CorrectionReceiver` lets several callers offer replies to one local writer. The
writer resolves each action when its turn arrives and runs the normal
[correction queue](correction-queue.md) checks. Only committed work survives a
restart. Keep the original delivery until you get a verified receipt. The
[local outbox](correction-outbox.md) can save it and retry busy offers.

## Try three desks and two slots

The [offline demo](../examples/correction_receiver_demo.py) gives Atlas, Birch
and Cedar separate reviews of the same map. Atlas stops listening during a slow
lookup. Birch gets the second slot. Cedar keeps its packet because both slots
are occupied.

```sh
export PYTHONPATH=src
python3 -m examples.correction_receiver_demo
```

```text
Atlas is in service. Birch is waiting. Pending requests    2
Receiver full. Cedar kept its packet.
Birch    recorded    entry 2
Atlas missed its receipt. Reopening the same database.
Atlas    duplicate    entry 1
Cedar    recorded    entry 3
Review entries after restart    3
```

The first receiver drains and closes. Its replacement reopens the same temporary
SQLite database. Atlas recovers the original entry number. Cedar gets a new
entry because the first offer never entered the receiver.

Try `--scenario renewed` to renew Birch's display grant while its reply waits.
The reviewer withholds Birch's receipt and the demo exits with status 2.
Atlas's decision remains recorded until the temporary directory is removed.

## Resolve a trusted action at service time

Authenticate the caller, action key and exact message in the host. Bind the
pair of identifiers to the original conversation, stage, writer, request and
selection independently of the packet. Preserve this binding across retries
and restarts. Never reuse the pair for a different action.

The [queue example](../examples/correction_queue_demo.py) prepares a fictional
expanded menu and a packet choosing East. The host separately remembers the
choice and looks up the current journal when the writer calls `resolve`.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

desk = Reader()

def resolve(caller, action):
    if (caller, action) != ("atlas", "pick"):
        return None
    return pw.CorrectionAction(
        desk.current, REQUEST, "qa:4", conversation="map-a",
        stage="expanded", writer="qa", latest=desk.latest,
    )

with TemporaryDirectory() as directory:
    queue = pw.CorrectionQueue.create(Path(directory) / "review.sqlite")
    packet = prepare(queue, desk, "map-a", "qa:4")
    with pw.CorrectionReceiver(queue, resolve, capacity=2, per_caller=1) as receiver:
        ticket = receiver.offer(packet, caller="atlas", action="pick")
        if ticket is None:
            print("Busy. Retain this packet for retry.")
        else:
            receipt = ticket.result()
            print(receipt["outcome"], receipt["sequence"])
```

A real resolver should read current authorization and journal state for each
attempt. Return `None` when the binding is unavailable or no longer authorized.
Supply a live `latest` callback so the queue can check the grant again inside
the write transaction. Coordinate changes to grants and journals with the
host if revocation must take effect atomically with commit.

## Handle overload, timeouts and shutdown

- Offer canonical submission bytes (1–1,024 bytes). Unpack [PWS1](correction-frame.md)
  first using the authenticated route. Both keys must match
  `[a-z][a-z0-9_-]{0,47}` in full.
- `capacity` defaults to 32. `per_caller` defaults to the smaller of 8 and
  capacity. Use integers satisfying `1 <= per_caller <= capacity <= 65536`.
  The running action counts toward both limits. `receiver.pending` includes
  all admitted, unfinished calls. The writer serves one request per ready
  caller in rotation, in admission order within each caller.
- An offer returning `None` means busy. Retry later with the original packet
  and keys. A ticket means admission only. `ticket.done()` includes failures.
  `ticket.admitted_ns` and `ticket.finished_ns` use the local `perf_counter_ns()`
  clock. The finish time is `None` until completion. Use `ticket.result()` for a receipt. On
  `WireError` from the offer or result, withhold acknowledgement.
- `ticket.result(timeout=1)` can raise `TimeoutError` while work continues.
  Keep the ticket or retry the same authorized action after losing contact.
  The receiver frees the slot even if nobody collects the result.
- Keep callbacks short, synchronous and safe to run on the writer thread.
  A blocked lookup delays everyone. Never wait on the same receiver from a
  callback. Context exit stops admission and drains accepted work.
  `receiver.close(timeout=1)` can time out during drain. Admission stays closed
  and you can call `close` again. A process exit can lose pending tickets
  and uncommitted work.
