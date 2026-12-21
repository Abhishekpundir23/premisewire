# Reuse evidence across desks

An audio desk records a working microphone, a fault report and a correction in one save. The front desk records the fault and the correction separately. Both end with the same events. Only the front desk recorded a stop between them.

```sh
python3 -m examples.journal_cache_demo > soundcheck.html
python3 -m examples.journal_cache_demo --json > soundcheck.json
```

Open `soundcheck.html` offline. Compare the three front desk histories. The JSON export contains the exact frames checked in [both languages](../tests/test_journal_cache_node.py).

## Choose the transfer

| What the reviewer has | What to send |
| --- | --- |
| No local copy of the closing evidence | Send an inline PWJ1 frame. |
| The exact closing events in a list | PWC1 carries the save boundaries. The reader validates every event on each use. |
| A checked local Journal containing the exact closing events | Use the same PWC1 frame with that journal as the cache. The reader reuses the writer histories it already checked. |
| A journal that is ahead, behind or from a different policy | Use inline delivery or obtain the exact closing history first. |

The point of reuse is to avoid reviewing the same old events on every delivery. The [cost comparison](../experiments/journal_cache/RESULTS.md) includes the case where a desk has to build its cache from scratch. In that case, sending the evidence inline was usually cheaper.

If only some writers are available locally, the [partial evidence experiment](journal-partial.md) can compare the actual messages before changing a workflow. The installed PWC1 reader still requires the complete closing events.

## Try the Python API

The example uses fixture pins. A real host must authenticate each destination, policy and target independently of incoming frames and cache contents. The receiving desk decides which history to accept.

```python
import json
from pathlib import Path

from premisewire import Journal, Watch, parse

folder = Path("examples/journal")
policy, events = parse((folder / "after.pw").read_text(encoding="utf-8"))
separate = json.loads((folder / "after.json").read_bytes())
together = json.loads((folder / "together.json").read_bytes())

archive = Journal(policy, "archive", events, boundaries=together)
front = Journal(policy, "release", events, boundaries=separate)
opening = Journal(policy, "release", events[:2], boundaries=separate[:2])
wire = front.update(opening.pin, cached=True)
review = Watch(opening, ["release.ready"])
saved, report = review.advance(wire, target=front.pin, cache=archive)
assert saved.pin == front.pin
assert saved.journal.snapshot == archive.snapshot
assert saved.pin != archive.pin
assert report["answers"]["release.ready"]["findings"]["conflict"] == "yes"
assert archive.visibility("release.ready")["findings"]["conflict"] == "no"
assert saved.advance(wire, target=front.pin, cache=archive)[1]["steps"] == []
```

Pass the same `cache=archive` argument to `Journal.apply`, `JournalStore.apply` or a [running session](journal-session.md). For durable work, commit with the store or session before acknowledging a delivery. Use `Watch.follow` to read the saved result. [Node.js](../integrations/node/journal.md) accepts a local Journal as the `cache` option on both the reader and the watch.

## Read another SQLite store after restart

This separate exercise uses the same release fixtures. It creates an archive and a reviewer in a temporary directory. The archive receives the complete evidence once. The reviewer has the two initial observations and needs only two more control bytes plus the 36-byte frame header.

```sh
d=$(mktemp -d)
ex=examples/journal
src="$ex/after.pw"
archive=$(premisewire journal pin archive "$src" "$ex/together.json")
opening=$(premisewire journal pin release "$ex/before.pw" "$ex/before.json")
target=$(premisewire journal pin release "$src" "$ex/after.json")

premisewire journal send archive "$src" "$ex/together.json" |
  premisewire journal apply archive "$src" "$d/archive.db" - --target "$archive"
premisewire journal send release "$ex/before.pw" "$ex/before.json" |
  premisewire journal apply release "$src" "$d/review.db" - --target "$opening"

premisewire journal send release "$src" "$ex/after.json" --cached --since "$opening" |
  premisewire journal apply release "$src" "$d/review.db" - --target "$target" \
    --cache-store archive "$d/archive.db"
premisewire journal watch release "$src" "$d/review.db" release.ready \
  --since "$opening" --target "$target"
```

Expect three saves in the archive, four in the release journal and a visible conflict at the reviewer. The command opens the named cache store read-only and reconstructs its complete state once per invocation. `--cache-store RECEIVER DATABASE` and `--cache FILE` are mutually exclusive. This avoids exporting an intermediate file. A long-running Python or JavaScript process can additionally reuse the same checked object.

## What is checked

- The canonical policy identity must match even for an empty cache. Each writer's history must extend the reviewer's existing history. The cache may put events from different writers in a different order.
- PWC1 identifies the writer for each new event and how the events were saved. The reader checks the new events, requires exact coverage and verifies the resulting target pin. Extra events are refused even if they do not affect the watched question. Missing or changed events, an altered grouping or an incorrect target invalidate the delivery.
- The origin's pin, grouping, receiver name and account permissions never transfer. A local object must come from the reader's normal validation path. Keep its private state under application control. For external input, parse events or verify a journal transfer first. Authorize access to the cached evidence separately.
- A retry must match the original frame for its stated starting pin. If the reply was lost after commit, a reopened reviewer at the trusted closing pin can supply its own journal as the cache for that exact retry. A new delivery still needs the new evidence.
- The [wire format](journal.md#format-for-other-implementations) and the 2,048-event limit are unchanged. Reuse still requires work to copy indexes, verify new events and open a database after restart. The measured times cover local synthetic streams.
