# When a release answer changes back

A build passes. A rerun fails and a later attempt passes. The rule in effect at that point reports a conflict. A revised rule considers only the latest attempt and reports a pass. The reviewer returns to an apparently unchanged answer. Who will tell them about the conflict?

A review ledger keeps that question open across restarts. It tracks the **answers in each accepted decision**. It does not infer a decision for each raw job event between deliveries. Use the [interval checks](review-interval.md) when the rule itself needs to consider those events.

## Try it offline

From the project root with Python 3.11 or later, generate the viewer and open `ledger.html`.

```sh
PYTHONPATH=src python3 -m examples.ledger_demo > ledger.html
```

Start at **Recovered failure 1**, step **4**, **Rerun plan**. Both the original and the latest answer support release. The note still shows the intervening conflict. Switch to step 5 to see what happens when the original rule comes back. The viewer uses a fixed acknowledgment schedule. Selecting a note in the browser has no effect on a real queue.

## Use the CLI

These blocks run together in a shell at the repository root. Prepare a private temporary directory with a synthetic history and three example policies. Only this exercise puts the trusted host files and incoming messages in the same directory.

```sh
export PYTHONPATH=src
d="$(mktemp -d)"
python3 - "$d" <<'PY'
from pathlib import Path
import sys
from experiments.ledger.scenarios import histories
from premisewire import canonical

path = Path(sys.argv[1])
demo = next(h for h in histories() if h.key == "b1-recovered1")
for pin, raw in demo.steps[0].tables.items():
    (path / (pin + ".pwt")).write_bytes(raw)
for i, step in enumerate(demo.steps, 1):
    (path / f"{i}.host").write_text(canonical(step.host))
    (path / f"{i}.feed").write_text(canonical(step.feed))
    (path / f"{i}.stamp").write_bytes(step.stamp)
PY
```

Record the first decision as reviewed. Deliver the next three in order. Each command starts a new process. This walkthrough leaves the citation open so you can choose one note yourself.

```sh
review_step() {
  epoch="$1"
  command="$2"
  shift 2
  python3 -m premisewire observer ledger "$command" "$d/$epoch.feed" \
    --case run-7400210 --reviewer release-desk --ledger "$d/queue.sqlite" \
    --authority "$d/$epoch.host" --rules "$d" --stamp "$d/$epoch.stamp" "$@"
}
review_step 1 enroll
review_step 2 advance
review_step 3 advance
review_step 4 advance
review_step 4 pending | tee "$d/open.json"
```

Look at the `recovery` note. It has two updates at epochs 2 and 4. For `release.approved`, the baseline and current values are both `supported`. The observed results include `conflict` and then `supported`. After reviewing this example, acknowledge only that note. Retry the same acknowledgment to simulate a lost reply. Deliver the fifth decision to see a fresh conflict.

```sh
ticket="$(python3 - "$d/open.json" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    rows = json.load(f)["pending"]
print(next(row["ticket"] for row in rows if row["id"] == "recovery"))
PY
)"
review_step 4 acknowledge --note recovery --ticket "$ticket"
review_step 4 acknowledge --note recovery --ticket "$ticket"
review_step 5 advance
```

The actions are `acknowledged`, `duplicate` and `advanced`. The new recovery entry starts at epoch 5. Its previous ticket no longer works. The release summary still covers earlier changes because you did not acknowledge that separate note.

## Host contract

Use `premisewire.ledger.ReviewLedger(path)` for the same operations in Python. The four arguments to `enroll`, `advance` and `pending` are callbacks. For `acknowledge`, pass the note ID and ticket first.

| Callback | Value |
| --- | --- |
| `authority()` | A fresh, independent decision from the authenticated host each time. Return `{"grant":"none"}` to deny. A full grant has exactly `grant: "both"`, `approval`, `previous` and `notes`. |
| `load_feed()` | The complete canonical feed as a dict, text or bytes. |
| `load_table(pin)` | Approved table bytes or a prepared table matching the requested artifact digest. |
| `load_stamp()` | The current full 32-byte [decision table stamp](decision-table.md). A note ticket or renewal cannot replace it. |

The nested `approval` is the normal table authority including the case, reviewer, opening, expected history digest, epoch, full grant and table binding. Use `previous: null` for the explicitly accepted starting point. Each later decision needs the exact preceding full stamp as lowercase hex and a strictly increasing approval epoch. The host must maintain the real order, including any changes made while a worker is offline. An epoch number alone cannot prove completeness. A receiver missing a predecessor refuses to advance. It cannot recover an update the trusted host never included.

Bind `notes` once, using 1–64 distinct IDs, each with an ordered subset of 1–32 approved goals, for example `[{"id":"summary","goals":["release.approved"]}]`. Keep the case, reviewer, opening, ordered goals and subscriptions stable. A different scope needs its own explicitly reviewed baseline. Keep working ledgers in private directories and preserve outstanding work when migrating. Missing state is an error on advance, read and acknowledgment.

The operation checks authority at entry, after each of the three input loads, inside the transaction, before commit and before returning. The host must serialize grant changes with disclosure or any consequential action. Polling cannot make a separate authority store atomic with SQLite. Callbacks should be fast and avoid reentering the database. On a permission loss the caller receives only `{"action":"deny"}`. If permission changed after commit, the change can already be durable. Recheck live authority and retry the same decision if it remains current. A write retry against a newer head fails. In the CLI, success exits 0, denial exits 1 and invalid inputs or state exit 2. At most one of the feed and stamp can use stdin.

## Recover missed decisions

If the receiver missed one or more approvals before the current one, use [catch-up](catchup.md). Supply a fresh grant for the entire sequence, the current feed, trusted historical metadata and the ordered stamps. The receiver verifies the window before it commits any changes. A single new decision still uses `advance`.

## What the queue can establish

- Every pending row identifies one note, first and last changed epochs, number of updates touching that note, and changed goals in subscription order. Each goal stores its baseline, current result and distinct resulting values in order of first appearance. Repeat oscillations increment the update count. The summary omits the full sequence and individual job records.
- A ticket binds the review scope, current stamp, preceding stamp and exact note summary. Acknowledging one note leaves other tickets intact. A new decision invalidates every old ticket, even if its answers agree. Only an authenticated reviewer acting through the host should acknowledge. A ticket alone carries no permission or proof of human attention.
- A private SQLite file contains one row per reviewer and case, including identifiers, selected answers, pending changes, digests and current confirmations. It may contain sensitive data. The checksum detects inconsistent storage. Protect the file and backups against disclosure, replacement and rollback. The host remains responsible for authentication, retention and access control.
- This receiver supports a single local SQLite store. Concurrent writers acquire a write transaction before reading state. Busy or damaged storage can fail the operation. Keep the source records and policies for full audit. An empty queue says only that there are no recorded pending changes to those notes. It cannot authorize a deployment.

See the [comparison and restart tests](../experiments/ledger/RESULTS.md) for the costs and limits of the design.
