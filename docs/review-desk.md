# Remember the rows a reviewer saw

The release desk prepares 20 notes. A reviewer sees only five before leaving. Saving the entire page at preparation would make 15 unseen notes look old on the next visit. The local desk issues one ticket per row. A trusted host confirms just the rows displayed. Reviewing the same queue in another session or process reads the same committed record for that reviewer.

## Try the two-reviewer demo

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m examples.review_desk_demo > desk.html
```

Open `desk.html`. Vary **Mira’s first page** and compare both columns. **Retry** resends the acknowledgement after the original response was lost. **Recovery** shows a new passing result. **Late tab** attempts to confirm a superseded display. The page replays a temporary SQLite experiment. It does not connect to a live database.

## Confirm one row from the terminal

This example runs from the checkout. Use a new temporary store and an independently pinned simulated feed. The host simulates a confirmed display of just the first row.

```sh
set -eu
export PYTHONPATH=src
d="$(mktemp -d)"
db="$d/review.db"
pin=40a61339c6e99db603ea5f7ad32097cc65186701aca7da608a3284e408468427
python3 -m examples.review_desk_demo --emit feed > "$d/feed.json"
python3 -m examples.review_desk_demo --emit notes > "$d/notes.json"
python3 -m premisewire tracked init "$db"
python3 -m premisewire observer apply "$db" "$d/feed.json" --case desk --expected "$pin"
python3 -m premisewire observer prepare-display "$db" "$d/feed.json" --case desk \
  --expected "$pin" --reviewer mira --notes "$d/notes.json" > "$d/page.json" || test "$?" = 1
python3 - "$d/page.json" > "$d/shown.json" <<'PY'
import json, sys
with open(sys.argv[1]) as page:
    first = json.load(page)[0]
print(json.dumps([{"id": first["id"], "ticket": first["ticket"]}]))
PY
python3 -m premisewire observer confirm-display "$db" --case desk --reviewer mira \
  --shown "$d/shown.json"
python3 -m premisewire observer prepare-display "$db" "$d/feed.json" --case desk \
  --expected "$pin" --reviewer mira --notes "$d/notes.json" || test "$?" = 1
```

The confirmation returns `[{"id":"brief","outcome":"saved"}]`. The final three attention labels are `open`, `new` and `new`. Try the [Node.js retry](../integrations/node/README.md#confirm-displayed-rows) in the same shell. The new worker should report `duplicate`.

The CLI writes one JSON value on success. Preparation returns exit 0 if all notes can stay and 1 if any still need attention. Both codes return valid queues. Confirmation returns 0 for saved or duplicate rows. An invalid request exits 2 with no partial result. Use `-` for either the feed or notes, or for the shown list. At most one file can read standard input. The database must be a real local file.

## Use Python

The following example uses temporary storage. Run it from the checkout with the package installed or `PYTHONPATH=src`. Each new worker can open the same existing store.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from examples.review_desk_demo import fixtures
from premisewire.observer import RunObserver
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

feed, notes = fixtures()
expected = "40a61339c6e99db603ea5f7ad32097cc65186701aca7da608a3284e408468427"
with TemporaryDirectory() as directory:
    path = Path(directory) / "desk.db"
    TrackedTurnStore.create(path)
    RunObserver(path).apply(feed, case_id="desk", expected=expected)
    desk = ReviewDesk(path)
    host = dict(case_id="desk", reviewer="mira")
    page = desk.prepare(feed, **host, expected=expected, notes=notes)
    # Simulate a successful display of the first row only.
    shown = [dict(id=page[0]["id"], ticket=page[0]["ticket"])]
    assert desk.confirm(**host, shown=shown)[0]["outcome"] == "saved"
    worker = ReviewDesk(path)
    assert worker.confirm(**host, shown=shown)[0]["outcome"] == "duplicate"
    again = worker.prepare(feed, **host, expected=expected, notes=notes)
    assert [r["attention"] for r in again] == ["open", "new", "new"]
```

## Host responsibilities

1. Authenticate the reviewer. Derive `reviewer` and the case from the trusted session. Use the full [observer history](observer.md) published in that store and an independently trusted current digest. Restrict database and ticket access to the host. A ticket alone cannot establish who viewed a row.
2. Supply the six [batch fields](review-batch.md#integrate-with-a-host) plus `instance` and `version` for each note. Pass 1 to 256 records with distinct IDs. The desk owns the [last display checkpoint](review-updates.md#save-only-what-was-displayed). It rejects a caller-supplied `seen` field.
3. Keep a positive integer version through 9007199254740991 for each reviewer, case and public note ID. Keep it stable when only the build advances. Increase it on permission changes, confirmation changes and replacement. A new note lifetime needs a fresh instance even under the same ID. Never reset the version on replacement. The reviewer, ID and instance each match `[a-z][a-z0-9_-]{0,47}` in full.
4. **Publish withdrawals explicitly.** Prepare that reviewer's affected rows with `grant` set to `none` and a newer version. Omitting a row leaves its ticket alone. A failed update rolls back the entire batch. Block any stale display or confirmation in the host while an access change is pending. A completely withheld queue can be prepared without reading the feed file, but still requires the current published digest.
5. Recheck authorization before showing a response. Confirm only the rows actually displayed with an array of exact `{id, ticket}` pairs. The CLI and Python return `id`, `action`, `reason`, `changed`, `attention` and `ticket` for each prepared note. Keep tickets out of public projections and logs. The host decides when it has reliable display acknowledgement. The desk cannot establish that a human read or understood a row.

## Freshness and recovery

The desk uses the existing v2 tracked store and its [published run](observer.md). It adds a table with one current record per reviewer, case and note ID. That record stores the note metadata, current ticket, pending checkpoint and last confirmed checkpoint. The table contains no raw job captures. A new instance drops the old display position. The history, original answers and review decisions stay unchanged.

Preparation checks previously published access and the current head before opening eligible evidence. It verifies one feed outside the writer lock. It checks the current head and versions again while committing all tickets together. A newer publication or note version makes older tickets unusable. Concurrent preparations of the same note version on the same head reuse the ticket.

Confirmation takes a SQLite writer lock and verifies every ticket against the reviewer, case, note and current head. A single stale, foreign or duplicate input ID rejects the whole list. A retry of an already committed ticket at the same version and head returns `duplicate`. If the response was lost, retry the same list. If the head or version advanced, prepare again and show the current result. Never copy an acknowledgement to a newer ticket.

An unconfirmed display can produce a repeat flag. In the [scripted comparison](../experiments/review_desk/RESULTS.md), the desk repeated seven flags while missing no new activity. This is a local SQLite authority for cooperating processes on one machine. It provides no cross-device transport, notification service or automatic proof of display.

## Explain a pending row

Before confirming a displayed row, its host can [verify why it needs attention](review-cause.md#use-a-pending-desk-ticket). The operation reads the last saved position and never acknowledges the ticket. A concurrent confirmation, withdrawal or publication invalidates the pending check.
