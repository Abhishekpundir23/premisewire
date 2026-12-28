# Retry a correction answer after a restart

Two Atlas QA conversations ask the same question and both select the East
midnight map export. Their [expanded replies](correction-expansion.md) are
byte-for-byte identical. A lost acknowledgement also causes one of those
replies to arrive twice. The local SQLite queue should keep **two** review
entries, one for each conversation.

A selection identifies what to review. To withdraw or reverse an assertion,
the writer must [preview and approve the change](correction-edit.md) with
new evidence and current write permission.

## Run the offline example

Run from the checkout. The [demo](../examples/correction_queue_demo.py)
creates a temporary database, reopens it after the first recorded
answer and removes it on exit. The map reports are fictional. No claim is edited.

```sh
export PYTHONPATH=src
python3 -m examples.correction_queue_demo
```

```text
QA opened the same midnight map export question twice.
QA expanded both lists. The queue contains 0 entries.
QA chose East (qa:4) twice.
The first acknowledgement was lost. Reopening the queue.
atlas-a returned duplicate for entry 1.
atlas-b returned recorded for entry 2.
2 entries for review. The journal is read-only.
```

| Add to the command | What to check |
| --- | --- |
| `--none` | QA explicitly requests clarification in both conversations. Each has one review entry. |
| `--scenario crossed` | The first packet arrives in the other conversation. Neither gets an entry. |
| `--scenario withdrawn` | A withdrawal invalidates the old menu even though East is still active. Neither gets an entry. |
| `--scenario renewed` | A new display grant invalidates the retry. The first entry remains committed. |

The last three runs exit with status 2. A failed retry does not tell you
whether an earlier attempt committed.

## Record an authenticated answer

Create a queue once with `CorrectionQueue.create(path)` in a private local
directory. Reopen that same file with `CorrectionQueue(path)` in every
worker. Keep the file across restarts. A missing database requires recovery.
Recreating an empty file would lose prior decisions.

The host assigns a fresh conversation ID for each question, including
identical ones. Use 1–48 lowercase ASCII letters, digits, underscores or
hyphens, starting with a letter. Never reuse an ID. Keep the original
request, authenticated writer, conversation, stage, selection and exact
packet together. Authenticate them outside the packet. A host that derives
its expected route or user action from incoming bytes cannot detect a
misdelivery or substitution reliably.

This shorter example simulates a direct choice on the two-row menu.
The two readers stand in for trusted hosts with the same current journal.
Production code must read the [current display grant](correction-choices.md#what-the-host-must-check)
on every call.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode

desk, qa = Reader(), Reader()
route = dict(conversation="atlas-a", stage="short")
menu = encode(pw.correction_choices(desk.current, REQUEST, view="short", **desk.access))
with TemporaryDirectory() as directory:
    path = Path(directory) / "review.sqlite"
    queue = pw.CorrectionQueue.create(path)
    queue.register("atlas-a", menu, desk.current, REQUEST, view="short", **desk.access)
    shown = pw.verify_correction_choices(menu, qa.current, REQUEST, view="short", **qa.access)
    assert "qa:4" in shown["choices"]
    # QA explicitly selected East. Both hosts know this action independently.
    reply = pw.answer_correction_choices(menu, qa.current, REQUEST, "qa:4", view="short", **qa.access)
    packet = encode(pw.correction_submission(encode(reply), **route))

    delivery = (packet, desk.current, REQUEST, "qa:4")
    first = queue.submit(*delivery, **route, **desk.access)
    queue = pw.CorrectionQueue(path)
    retry = queue.submit(*delivery, **route, **desk.access)
    assert (first["outcome"], retry["outcome"]) == ("recorded", "duplicate")
    assert first["sequence"] == retry["sequence"] == 1
    assert len(queue.entries()) == 1
```

## Choose the right stage

Register the exact initial menu with view `short` or `all`. Registering
the same menu again for the same ID never resets a completed stage.

| Submitted stage | Authenticated choice | First successful result |
| --- | --- | --- |
| `short` | `"all"` when Show all is available | `expanded` without a sequence number |
| `short` or `all` | A displayed ID or explicit `None` | `recorded` with a sequence number |
| `expanded` | An ID on the expanded display or explicit `None` | `recorded` with a sequence number |

For Show all, send the original `short` action first. The queue and writer
each rebuild the [expanded display](correction-expansion.md). Send the
subsequent choice under `expanded` using the original conversation ID.
The stage `all` is reserved for an initial chronological menu.

The result includes the submitted conversation, stage, outcome and sequence.
An exact, still-current retry returns `duplicate` with the original sequence,
or `None` for a repeated Show all action. It cannot reopen the conversation.
Conflicts, invalid packets and stale actions raise `WireError`. Check
`queue.status(conversation)` for the stored stage and sequence.

## Operate the queue

- Use canonical UTF-8 JSON without a trailing newline. The private
  `premisewire/correction-submission/1` envelope contains `format`,
  `conversation`, `stage` and the original `reply` object. The reply fits
  in 512 bytes and the envelope in 1,024. The [Node.js helpers](../integrations/node/correction-submission.mjs)
  use the same format. `read_correction_submission` checks shape and route
  only. The queue rechecks the reply against the retained menu and live grant.
- SQLite serializes queue writes. Keep permission lookups synchronous and
  short. If a revocation must take effect before commit, coordinate grant
  and journal changes with the queue operation on the host.
- Read committed rows in sequence order with
  `queue.entries(after=0, limit=50)`. Use the last returned sequence as the
  next cursor. Limits range from 1 to 100. Protect the stored menus,
  expanded displays, conversation IDs, selections and sequence numbers.
  The queue omits request text and evidence.
  Recheck permissions before using a result or displaying evidence.
- One recorded answer per conversation is a property of this database.
  Another worker can still read the same row. Make any downstream delivery
  idempotent and authorize any change separately.
