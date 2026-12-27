# Recover lost confirmations during a burst of retries

Use `submit_read_first` when most deliveries are likely to be repeats of committed actions. For ordinary mixed traffic use [`CorrectionQueue.submit`](correction-queue.md). Both take the same canonical submission and independent host inputs. Both can record a new decision if the first attempt never arrived.

## Try a lost confirmation

In this [offline example](../examples/correction_retry_demo.py), QA chose East from the expanded list. The reviewer recorded the answer, then restarted before confirming it. Another connection holds a SQLite writer reservation when the retry arrives.

```sh
export PYTHONPATH=src
python3 -m examples.correction_retry_demo
```

```text
QA chose East. The confirmation was lost.
Another connection holds the writer reservation.
The retry finished before the reservation was released.
Received duplicate for entry 1.
Review entries after retry    1
```

Pass `--scenario missing` to see the original delivery lost before commit. The retry uses the normal writer path and records entry 1. With `--scenario renewed` the original display grant has changed. The reviewer withholds the acknowledgement and the example exits with status 2.

## Integrate a retry

Keep the original selection, conversation, stage and current authorization source independently of the incoming message. Here the [queue fixture](../examples/correction_queue_demo.py) opens the menu, handles Show all and returns the envelope for a fictional action.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

desk = Reader()
with TemporaryDirectory() as directory:
    path = Path(directory) / "review.sqlite"
    queue = pw.CorrectionQueue.create(path)
    packet = prepare(queue, desk, "atlas", "qa:4")
    route = dict(conversation="atlas", stage="expanded")
    first = queue.submit(packet, desk.current, REQUEST, "qa:4", **route, **desk.access)

    queue = pw.CorrectionQueue(path)
    result = pw.submit_read_first(
        queue, packet, desk.current, REQUEST, "qa:4", **route, **desk.access
    )
    assert result["outcome"] == "duplicate"
    assert result["sequence"] == first["sequence"]
    assert len(queue.entries()) == 1
```

For [PWS1 messages](correction-frame.md), unpack the frame with the expected route first. Authenticate the action separately. Supply the current journal and a fresh permission lookup on every call. Treat `WireError` as a failed delivery and withhold the receipt. A retry is never permission to alter the claims.

## How the queue handles races

1. The reader validates the route and opens a query-only transaction against the same queue identity. A saved answer must match the original selection, stage, exact reply, current journal and live grant. A retry of Show all checks the retained expansion and never returns a later answer's sequence.
2. If there is no committed step to confirm, the reader closes the transaction. The normal writer reads the database again and checks the action under the writer lock. A competing decision can turn a miss into a duplicate or a conflict. Permission renewal can invalidate the attempt.
3. The caller receives the normal receipt. The initial read can still wait for an exclusive lock, and a miss costs a second transaction. The host must coordinate changes to external grants and the journal if they need to take effect atomically with queue operations.

Use `queue.status` for read-only inspection of historical progress. Only a verified submission can acknowledge a current action. The [four-process comparison](../experiments/correction_contention/RESULTS.md) explains when to pay for the extra read and when to consider a bounded single writer.
