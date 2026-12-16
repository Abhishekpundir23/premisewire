# Check the evidence revision when saving an answer

A reviewer asks whether a passing build's receipt is still current. A passing rerun arrives after the worker samples the source but before it can save its answer. The verdict is unchanged. The old receipt is out of date.

A [shared turn](turns.md) can stop a duplicate worker. A **tracked turn** also binds the question to the revision known to a trusted observer. The worker compares that revision with the current publication in the same SQLite transaction that records its decision. A newer publication wins if it commits first.

Try the [terminal walkthrough](../examples/tracked_demo.py) and [interactive comparison](../experiments/tracked/RESULTS.md) from the checkout with Python 3.11 or later. Open `tracked.html` locally. The walkthrough uses temporary storage and a scripted correction. The [process tests](../tests/test_tracked_workers.py) also exercise actual SQLite contention with Python and Node.js.

```sh
PYTHONPATH=src python3 -m examples.tracked_demo
PYTHONPATH=src python3 -m experiments.tracked.explorer > tracked.html
```

## Try the operator commands

Install PremiseWire in a virtual environment. Run this Bash example from the checkout. It uses fixed local fixtures for the trusted pins. A live operator needs a trusted, ordered source of revisions, plus a current observation when processing the reply.

```sh
set -eu
folder="$(mktemp -d)"
db="$folder/desk.db"
before=examples/rerun/before.json
after=examples/rerun/after.json
fingerprint() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["fingerprint"])' < "$1"
}
original="$(fingerprint "$before")"
observed="$(fingerprint "$after")"
printf '%s\n' "$observed" > "$folder/current"
premisewire tracked init "$db"
premisewire tracked publish "$db" --case parcel --revision 7 --fingerprint "$observed"
premisewire tracked issue "$db" --session desk --turn review-7 --case parcel \
  --revision 7 --baseline "$original" --observed "$observed" --anchor status \
  --mode focused --grant receipt --ttl-seconds 300 > "$folder/question"
premisewire scope reply switch "$folder/question" > "$folder/reply"
premisewire tracked finish "$db" "$folder/reply" "$before" "$after" \
  --session desk --turn review-7 --confirmed receipt --observe "$folder/current"
premisewire tracked publish "$db" --case parcel --revision 8 --unavailable
premisewire tracked head "$db" --case parcel
premisewire tracked status "$db" --session desk --turn review-7
```

The only answer is `{"receipt_current":false}` inside the `answered` result. After the outage, `status` still reports `state="answered"` at revision 7. It now also reports `published_revision=8` and `publication="unavailable"`. An earlier decision cannot authorize later use. The temporary folder remains for inspection.

Only the [canonical question and reply](clarify.md#wire-and-outcomes) travel to and from the agent. The revision stays in the host database, linked by a never-reused turn ID. The host must authenticate the session, control the database path and evidence sources, set the grant and obtain an independent selection. Never give the agent authority to publish its own observations.

## Publication rules

For saved GitHub run histories, the [offline observer](observer.md) validates the captures and derives revisions from a trusted sequence. The manual publication rules below apply to separate cases. A case cannot switch between the two publishers.

- Each case denotes a single ordered evidence stream across all sessions in this store. Use a separate case for each independent stream. Use distinct stores for separate trust domains. No automatic mapping from repository names or workflow runs is performed.
- The observer assigns a positive revision up to `9007199254740991`. Use the source's ordering. Renumbering by delivery time can make an old notification look new. A publication supplies the complete current fingerprint or explicitly marks it unavailable. Gaps are allowed. Publishing a raw fingerprint assumes the observer has already validated the source.
- An exact repeat of the current publication succeeds without advancing the revision. Older revisions and different content at the same revision fail. The store retains the latest publication per case and the bound revision per question. It does not keep a full notification history.
- A new revision invalidates older questions even if the fingerprint is identical. This includes a change followed by restoration. After an outage, publish a higher revision with a current fingerprint and ask a new question. An unavailable publication cannot support a new question.
- `tracked issue` requires both the current revision and the same fingerprint in `--observed`. This pairing and any `--replaces` operation are atomic. A failed binding cannot silently replace a live question. A successor requires fresh authorization and confirmation.

## Python and Node.js

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire.tracked import TrackedTurnStore

with TemporaryDirectory() as folder:
    path = Path(folder) / "tracked.db"
    observer = TrackedTurnStore.create(path)
    observer.publish(case_id="parcel", revision=1, fingerprint=None)
    worker = TrackedTurnStore(path)
    assert worker.head(case_id="parcel") == {
        "case": "parcel", "revision": 1, "fingerprint": None
    }
```

For a live question, use the [worker example](turns.md#integrate-a-worker) with `TrackedTurnStore` for both processes. Publish the opening fingerprint before calling `issue` and pass the exact version as `revision`. `finish` still requires the external freshness reader and the same independent caller selection. The [Node.js example](../integrations/node/README.md#finish-a-revision-tracked-turn) calls `finishTrackedTurn` against the same database. The terminal example above shows a complete Python flow.

| Point in time | What the worker does |
| --- | --- |
| A newer publication committed before the claim | Consumes the turn with no reply parsing or evidence callbacks. The CLI may already have buffered the reply. |
| A publication commits during loading or after the external sample | Rechecks the revision before recording an answer. An outage returns `unavailable` and a newer available revision returns `superseded`. Both withhold fields. |
| A competing publication rolls back | Uses the last committed revision. A failed notification cannot establish new truth. |
| A newer publication commits after an answer | Preserves the original outcome. A later status query shows the newer publication separately. |
| The external reader detects an unpublished update | Withholds the answer even though the publication may still be `matched`. |
| Both the observer and reader miss a change | A stale answer is possible. The stored revision cannot prove unobserved source state or freshness at delivery. |

`state` records the turn lifecycle. `publication` compares its original revision with the head **at inspection**. `matched` refers only to that comparison. Claims and final decisions honor expiry, cancellation, replacement and narrower grants as in the [shared store](turns.md#recover-after-a-failure). An in-flight read cannot be undone. A source check that already withheld the answer keeps its outcome. Updates to another case do not invalidate this turn, though SQLite writers can still contend for the same file.

## Compatibility

Use `tracked init` for a new v2 file. Use `turns` for existing v1 files. The two worker APIs reject the other schema before claiming anything. Existing stores are left intact. Finish or retire outstanding questions on their original authority. Start with fresh case publications and fresh, globally unique turn IDs on the new one. Restoring an old copy, reusing IDs, untrusted file access or uncoordinated writers fall outside this guarantee.

The [comparison](../experiments/tracked/RESULTS.md) demonstrates the same correctness as a per-case SQL check at commit on 18 schedules. It does not establish a performance advantage or eliminate missed updates.
