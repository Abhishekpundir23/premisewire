# Read one value after a correction

A release assistant needs to fill one cell in a report. Mira saw a failing build and then a recovery. Jo last looked before the failure. The first change each person missed points in a different direction. The host already knows the answer and can fill that cell directly.

## Try a recovery

Run from the project root with Python 3.11 or later. This creates a private synthetic queue in a temporary directory.

```sh
d="$(mktemp -d)"
PYTHONPATH=src python3 examples/review_tool_demo.py --write-case "$d"
PYTHONPATH=src python3 -m premisewire observer destination "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira --id brief --field status \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" --packets "$d/packets.json"
```

```json
{"after":"supported","field":"status","id":"brief","now":"unverified","revision":3}
```

Mira's first unseen status became `supported` at revision 3. That observation says nothing about later revisions. Run the last command again with `--id audit --field receipt_current` to see the original receipt expire at revision 2. The result is the JSON boolean `false`. Preserve it even in code where a false value is easy to confuse with a missing field.

## What the host checks

1. Authenticate the reviewer and choose the case, note and field. Supply trusted paths and the independently pinned digest. See [preparing a review](review-tool.md) for the files. Keep paths, tickets and credentials outside model input.
2. The command runs the same lookup as `get_review_cause`. It verifies the evidence and rechecks the publication and pending tickets for the whole queue. Only a new change containing the selected field qualifies. A gap, a withheld comparison, a stale ticket anywhere in the queue or a missing field yields exit 2 with no value on stdout.
3. On success the command exits 0. Deliver the selected field only to a permitted recipient. Check again if access or the publication may have changed. The command neither confirms a display nor consumes a ticket. Use the [review desk](review-desk.md) to confirm what was actually shown.

A note's first relevant event might affect a different field. The lookup never skips ahead to a more convenient event. Status is one of `supported`, `refuted` or `unknown`. The receipt flag describes whether the original receipt still matched immediately after the event. `now` always says `unverified`. A live decision requires a fresh check.

## Embed the reader

If a trusted host already has fresh `structuredContent` from the review tool, it can select a value without starting a second process. This example illustrates the shape of a response.

```python
from premisewire.review_direction import review_destination

row = {
    "id": "audit",
    "attention": "new",
    "cause": {
        "kind": "change",
        "revision": 2,
        "fields": {"receipt_current": [True, False]},
    },
}
selected = review_destination(row, "receipt_current")
assert selected == {
    "id": "audit", "field": "receipt_current", "revision": 2,
    "after": False, "now": "unverified",
}
```

Both Python and [Node.js](../integrations/node/README.md#read-one-value-after-a-review-change) check the shape of the entire row before returning one value. Python raises `WireError` and Node.js throws on invalid input. A hand-built row can pass those shape checks. The embedding host must establish provenance, freshness and permission itself. A forwarded result cannot prove its own source.

Use [the full report](review-report.md) when the reader needs a sentence or a comparison with a proposed claim. The [direction study](../experiments/direction/RESULTS.md) shows why the host fills factual fields itself.

For multiple cells or a draft that leaves the host, [pass references](review-refs.md) and verify the complete report at delivery.
