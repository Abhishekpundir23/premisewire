# Send a correction as one compact message

PWS1 is an optional binary representation of a
[correction submission](correction-queue.md). It carries the conversation,
stage and complete reply. The receiver recovers the exact canonical JSON
bytes and hands them to the existing queue. Keep JSON as the default for
text channels and for inspecting private messages locally.

## Try the lost confirmation example

The [offline demo](../examples/correction_frame_demo.py) uses two local
readers and a temporary SQLite file. QA asks for all the map reports, picks
East, then retries the same answer after the reviewer restarts.

```sh
export PYTHONPATH=src
python3 -m examples.correction_frame_demo
```

```text
Atlas sent a 175-byte menu. QA asked to see all reports.
QA chose East (qa:4).
Confirmation lost. Reopening the queue and retrying the same frame.
Retry returned duplicate for entry 1.
Review entries after retry    1
Bytes including the menu, Show all, answer and retry
PWS1    175 + 46 + 50 + 50 = 321
Routed JSON    175 + 234 + 239 + 239 = 887
JSON with route supplied separately    175 + 136 + 138 + 138 = 587
Only PWS1 carried the replies. The journal is read-only.
```

The opening menu is identical in all three totals. **Routed JSON** includes
the conversation and stage. The last row counts bare JSON replies and
assumes the transport already binds the conversation and stage to each
message at no extra cost. A bare reply alone cannot identify its
conversation. These figures exclude authentication, transport framing,
confirmations and local storage. The queue stores the same decisions
regardless of the message encoding.

Add `--none` to ask for clarification. Try `--scenario crossed` for a wrong
destination or `--scenario withdrawn` to withdraw West before East arrives.
Both stop before recording an answer. With `--scenario renewed`, a new
display grant blocks the retry, even though entry 1 remains on disk.
These three refused deliveries exit with status 2.

## Use PWS1 with a queue

Agree on PWS1 before exchanging messages. Preserve boundaries and send one
frame per message. Supply the expected conversation and stage from the
authenticated action on each host. Here the two readers use the same
fictional action to select East directly from the short menu.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode

desk, qa = Reader(), Reader()
route = dict(conversation="atlas-a", stage="short")
menu = encode(pw.correction_choices(desk.current, REQUEST, view="short", **desk.access))
with TemporaryDirectory() as folder:
    queue = pw.CorrectionQueue.create(Path(folder) / "review.sqlite")
    queue.register("atlas-a", menu, desk.current, REQUEST, view="short", **desk.access)
    pw.verify_correction_choices(menu, qa.current, REQUEST, view="short", **qa.access)
    reply = pw.answer_correction_choices(menu, qa.current, REQUEST, "qa:4", view="short", **qa.access)
    envelope = encode(pw.correction_submission(encode(reply), **route))
    frame = pw.pack_correction_submission(envelope, **route)

    # Send only frame. The reviewer already knows the original route and choice.
    restored = pw.unpack_correction_submission(frame, **route)
    assert restored == envelope
    result = queue.submit(restored, desk.current, REQUEST, "qa:4", **route, **desk.access)
    assert result["outcome"] == "recorded"
```

The [Node.js codec](../integrations/node/correction-frame.mjs) exposes
`packCorrectionSubmission(bytes, conversation, stage)` and
`unpackCorrectionSubmission(bytes, conversation, stage)`. Both return a
`Buffer`. Keep the original frame for retries. Withhold a message when
decoding fails. Never guess another format or silently retry as JSON.

## Frame layout

Fields appear in order. All lengths count bytes. The source envelope is
canonical UTF-8 JSON of at most 1,024 bytes. A PWS1 frame occupies 40–137
bytes. It has no padding, delimiter or trailing data.

| Field | Bytes | Values |
| --- | ---: | --- |
| Magic | 4 | ASCII `PWS1` |
| Stage | 1 | `0` short, `1` full chronological (`all`), `2` expanded |
| Conversation length | 1 | N from 1 to 48 |
| Conversation | N | ASCII conversation ID |
| Digest | 32 | The original 64 lowercase hex digits as binary, from `menu` at stages 0 and 1 or `display` at stage 2 |
| Selector | 1 | `0` explicit None, `255` Show all at stage 0 only, or W from 1 to 48 |
| Writer | W | ASCII writer name, present only for an ID |
| Sequence | 2 | Unsigned big-endian integer from 1 to 2,048, present only for an ID |

Both names must match `[a-z][a-z0-9_-]{0,47}` in full. A writer and
sequence restore the ID as `writer:sequence` in decimal without leading
zeros. For example, the final five bytes `02 71 61 00 04` mean `qa:4`.
The selector alone ends a None or Show all frame. Reject any other selector.

Decoding checks shape and route. A changed digest or a different valid ID
can still decode. Authenticate the exact message separately and keep the
original action, current journal and live permission independent of the
frame. The queue verifies them before recording a choice or acknowledging
a retry. Any later change to the report needs separate authorization.
