# Recover decisions missed while offline

A reviewer leaves at step 1. A rerun fails and then recovers. A later rule change makes the release answer look exactly as it did before the reviewer left. A single comparison hides the conflict. The ledger can now reconstruct the missed decisions together, update the open notes in one SQLite transaction and return only the current queue.

## See it happen

From a source checkout with Python 3.11 or later, run the following and open `catchup.html`.

```sh
PYTHONPATH=src python3 -m examples.catchup_demo > catchup.html
```

The **Rerun plan** in **Recovered failure 1** shows support at both ends and a conflict in between. Change the delivery to omit step 2 or swap the steps. Both attempts leave the ledger at step 1. Try withdrawing access and sending the same update twice. Each choice starts a separate simulation.

## Try it with the CLI

Run these blocks in one shell at the repository root. This exercise uses synthetic data and keeps the host's files and incoming receipts together in a temporary directory. An actual service must keep the host's authorization decisions independent of the sender.

```sh
export PYTHONPATH=src
d="$(mktemp -d)"
python3 - "$d" <<'PY'
from pathlib import Path
import sys
from experiments.catchup.scenarios import batch
from experiments.ledger.scenarios import histories
from premisewire import canonical

d = Path(sys.argv[1])
steps = next(h.steps[:4] for h in histories() if h.key == "b1-recovered1")
for pin, data in steps[0].tables.items():
    (d / (pin + ".pwt")).write_bytes(data)
for name, step in (("start", steps[0]), ("return", batch(steps)), ("now", steps[-1])):
    (d / (name + ".host")).write_text(canonical(step.host))
    (d / (name + ".feed")).write_text(canonical(step.feed))
    (d / (name + ".stamp")).write_bytes(step.stamp)
(d / "cut.stamp").write_bytes((d / "return.stamp").read_bytes()[32:])
PY
```

Enroll the first decision as already reviewed. Simulate the incomplete receipt sequence. The CLI rejects it with exit code 2 and no report. In this exercise the host can independently inspect the starting point using its original fixture.

```sh
review_window() {
  python3 -m premisewire observer ledger "$1" "$d/$2.feed" \
    --case run-7400210 --reviewer release-desk --rules "$d" \
    --ledger "$d/desk.sqlite" --authority "$d/$2.host" --stamp "$d/$3.stamp"
}
review_window enroll start start
result=0
review_window catch-up return cut > "$d/rejected" 2> "$d/error" || result=$?
test "$result" = 2 && test ! -s "$d/rejected"
review_window pending start start
```

Deliver the complete sequence. Repeat it to model a lost reply. Read the resulting queue using only the current approval and last stamp.

```sh
review_window catch-up return return
review_window catch-up return return
review_window pending now now
```

The three actions are `advanced`, `duplicate` and `pending`. All three show the same four pending notes at epoch 4. In the `recovery` note, `release.approved` changed twice. Its observed values are `conflict` then `supported`. To act on one current ticket, use the ordinary [ledger acknowledgment](review-ledger.md) with the current host, feed and single stamp.

## Connect a receiver

Call `ReviewLedger(path).catch_up(authority, load_feed, load_table, load_stamps)`. Use the [ledger host contract](review-ledger.md) for all operations. Only catch-up takes an additional top-level field in a full grant, and a sequence of receipts. A denial still needs only the grant field.

| Input | Supplied independently |
| --- | --- |
| Current authority | The authenticated host decides whether the reviewer can read the entire window now. It supplies the standard `grant`, `approval`, `previous` and `notes` plus `history`. The host must withhold access if even one historical decision is outside the permitted scope. |
| Historical records | `history` contains 1–31 missed approvals, oldest first. Exclude both the already saved decision and the current one. Each record has exactly `epoch`, `expected`, `revision`, `table` and `previous`. There is no historical permission or incoming answer in a record. |
| Evidence | `load_feed()` returns the entire current run feed as for `advance`. Each historical `revision` selects a prefix with its own independently approved digest in `expected`. Revisions can stay the same or increase. They start no earlier than the opening and end no later than the current feed. |
| Rules | `load_table(artifact)` reads approved bytes or a matching prepared table. Each `table` binding includes the artifact digest, Rego source digest and ordered goals. The goals, case, reviewer, opening and saved notes must be stable. |
| Delivery | `load_stamps()` returns 2–32 consecutive raw [table stamps](decision-table.md), each 32 bytes. Include every missed stamp and the current one. Omit the saved starting stamp. There is no delimiter or trailing newline. |

Each historical `previous` and the current top-level `previous` identify the immediately preceding stamp in lowercase hex. The first new decision must follow the durable ledger head. Approval epochs strictly increase and need not be consecutive integers. The ordered links come from the trusted host. A forged or incomplete source of authority could conceal decisions. The stamps carry no identity or grant.

The sender can concatenate the existing Python or Node.js receipts. The following Python example uses only synthetic envelopes. It also shows why a receiver should request a new window if another worker advances part of the way while verification is running.

```sh
python3 - "$d" <<'PY'
from pathlib import Path
import sys
from experiments.catchup.scenarios import batch
from experiments.ledger.scenarios import histories
from premisewire import WireError, canonical
from premisewire.ledger import ReviewLedger

steps = next(h.steps[:4] for h in histories() if h.key == "b1-recovered1")
desk = ReviewLedger(Path(sys.argv[1]) / "other.sqlite")
desk.enroll(*steps[0].args())
desk.advance(*steps[1].args())
try:
    desk.catch_up(*batch(steps).args())
except WireError:
    assert desk.pending(*steps[1].args())["epoch"] == 2
else:
    raise RuntimeError("overlap should have required a fresh host decision")
print(canonical(desk.catch_up(*batch(steps[1:]).args())))
PY
```

Use `advance` for one new decision. If the backlog exceeds 32 decisions, this API cannot verify it in one transaction. Keep the earlier queue intact until the host can supply an authorized recovery path. Splitting it into independently approved windows can expose intermediate states and needs its own workflow design.

## Interruption and access rules

1. Verify the latest feed and opening, reconstruct every requested prefix from the checked observations, reevaluate the approved policies and compare every link and receipt. No intermediate report is exposed. A failure here leaves SQLite untouched.
2. Under a write lock, read the durable row again. An acknowledgment that completed while verification was running counts. A concurrent advance to an intermediate step requires a fresh window. A matching final head and predecessor return `duplicate`, preserving acknowledgments already made at that head. This describes the current state. It cannot prove that an identical packet reached it earlier.
3. Fold the decisions into the pending summaries. Save one row once. If the service stops before commit, retry from the original head. After commit the same verified delivery returns the current queue without reapplying the changes. Independent actions taken by downstream services are outside the transaction.

The receiver rereads the current authority at entry, after loading the feed, after each table, after the stamps, under the lock, before commit and before returning. A withdrawn grant yields only `{"action":"deny"}` and exit code 1. Withdrawal before commit rolls back the update. Withdrawal after commit suppresses the reply and leaves the committed state in place. The host must coordinate revocations with actual disclosure and independently recheck permission at use. This API never grants permission to deploy.

[Compare endpoint checks, full replay, sequential writes and catch-up](../experiments/catchup/RESULTS.md).
