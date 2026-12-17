# Does this note still hold?

A release manager records that the required jobs passed. A rerun passes again. The verdict still holds, but a note that cited the first receipt as current needs another look. If the jobs failed between those passes, both notes need review.

## Try six histories offline

Run from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m examples.recheck_demo > recheck.html
```

Open `recheck.html`. Under **Passing rerun**, change **Note covers** from **Verdict** to **First receipt**. Then choose **Checks restored** and switch back to **Verdict**. The second history contains an intervening failure. All permissions, confirmations and notes in this walkthrough are simulated.

## Save the opening with the note

Only use this operation for an existing, correctly recorded answer. The host must bind these items to the original note when the [tracked turn](tracked.md) finishes.

- Save the exact [observer head](observer.md) for the revision that supplied the answer. It has a case, revision, fingerprint and history digest. An unavailable observation cannot open a note.
- Save the scope of the note (`status`, `receipt` or `both`) and the caller's independent confirmation of that choice. A caller's selection and permission to see it are separate facts.
- Keep the complete history. Save the original question's baseline fingerprint. The checker must find that capture at or before the opening. Each later comparison uses that same receipt. For example, if a note at revision 2 says receipt 1 is obsolete, another rerun may leave the note correct. A note saying receipt 2 is current can need review after the very same rerun.

For each review, supply a fresh comparison grant and an independently trusted digest for the target feed. A host can [restore a feed from a delta](feed-delta.md) before checking it. Keep the opening, permissions and confirmations under host control. This offline checker cannot authenticate them, verify the wording of a note or discover observations the collector missed.

## Reproduce a decision

Install the package and run from the checkout. The example simulates a confirmed note covering both fields. The fixture digests were calculated in advance. The target changes both fields, so the command exits 1.

```sh
set -eu
d="$(mktemp -d)"
db="$d/review.db"
a=examples/rerun/before.json
b=examples/rerun/after.json
first=ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775
second=3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377
premisewire observer build --case parcel "$a" > "$d/first"
premisewire observer build --case parcel "$a" "$b" > "$d/target"
premisewire tracked init "$db"
premisewire observer apply "$db" "$d/first" --case parcel --expected "$first"
premisewire observer head "$db" --case parcel > "$d/opening"
premisewire observer recheck "$d/target" --opening "$d/opening" --case parcel \
  --baseline 5b6e466b0ea75512d1c3e6a62343222f6ea92ed2e1f0ecf2c9511f182bd00a15 \
  --expected "$second" --select both --confirmed both --grant both || test "$?" = 1
```

The final line is `{"action":"ask","changed":["receipt_current","status"],"reason":"changed"}`. Use `-` for either the feed or the opening to read one from standard input. Set `--confirmed missing` if no independent confirmation exists. Use `--grant none` if permission is absent.

## What the host can do

The table gives the order of evaluation after validating the host arguments. A partial grant cannot silently narrow a note. In the first three cases the CLI skips reading the feed. These outcomes say nothing about its validity.

| Condition | Action | Reason |
| --- | --- | --- |
| Current grant omits any selected field | deny | denied |
| Confirmation absent | ask | unconfirmed |
| Confirmation differs from the note | ask | mismatch |
| Latest observation unavailable | wait | unavailable |
| Earlier interruption after the note was written | ask | interrupted |
| Any selected field differed at any later observation | ask | changed |
| All selected values stayed observable and equal | retain | unchanged |

Before comparing evidence, the reader validates the full feed, its authorized digest and the exact opening prefix. A fork fails even if two histories end with the same capture. Malformed input or failed verification exits 2. Only `retain` exits 0. Other decisions exit 1. Only the `changed` reason lists field names. Every decision omits the values.

A note can correctly say the original receipt is **no longer current** across several subsequent attempts. The field under review is that yes/no claim. Likewise, an unchanged unknown verdict can be retained as unknown.

The host can leave an archived note in place on `retain`. The operation never writes a review, reopens a turn or authorizes another answer. Sending an answer requires a new turn, fresh permission, confirmation and freshness checks. A pinned target can already be out of date.

## Use Python or Node.js

The Python example repeats the same comparison inside a temporary store. Pass `None` in Python or `null` in [Node.js](../integrations/node/README.md#recheck-an-existing-note) for missing confirmation.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire.observer import RunObserver, build_feed
from premisewire.protocol import decode
from premisewire.recheck import assess_review
from premisewire.tracked import TrackedTurnStore

samples = [decode(Path(f"examples/rerun/{name}.json").read_bytes())
           for name in ("before", "after")]
first = "ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775"
expected = "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377"
with TemporaryDirectory() as folder:
    path = Path(folder) / "review.db"
    TrackedTurnStore.create(path)
    observer = RunObserver(path)
    base = build_feed(case_id="parcel", samples=samples[:1])
    observer.apply(base, case_id="parcel", expected=first)
    opening = observer.head(case_id="parcel")

result = assess_review(
    build_feed(case_id="parcel", samples=samples),
    case_id="parcel", expected=expected, opening=opening,
    baseline="5b6e466b0ea75512d1c3e6a62343222f6ea92ed2e1f0ecf2c9511f182bd00a15",
    select="both", confirmed="both", grant="both",
)
assert result == dict(action="ask", changed=["receipt_current", "status"], reason="changed")
```

Read the [comparison with five alternatives](../experiments/recheck/RESULTS.md) for the effect of changing this rule.

## Several notes about one run

Use the [batch reader](review-batch.md) to compare up to 256 notes against the same verified history. Each note retains its own opening, original receipt, grant and caller selection.
