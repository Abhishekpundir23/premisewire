# Recover an arrival after losing the reply

A review worker saves a draft. A second worker deposits it in Mira's inbox and exits before the first worker learns the result. Meanwhile, another reviewer publishes a correction. The sender needs to know whether to retry. Mira needs to know whether the old report is still safe to open. **Those questions can have different answers.**

Use `ReviewDelivery` when the sender, recipient and authority share one private local v2 review database. The sender keeps one stable request ID across retries. The recipient records a single arrival for that ID. Only `read` can return report values. A receipt describes history and grants no access.

## Try a lost reply

Run from the checkout on macOS or Linux with Python 3.11+. Each command starts a new process. This example lets Mira request just the status of Brief. The trusted host selects the fields and stores the original digest before the delivery worker starts.

```sh
set -eu
export PYTHONPATH=src
d="$(mktemp -d)"
python3 -m examples.review_tool_demo --write-case "$d"
echo '[{"id":"brief","field":"status"}]' > "$d/slots"
python3 -m premisewire observer refs "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
  --packets "$d/packets.json" --slots "$d/slots" > "$d/menu"
pin="$(python3 -m premisewire observer save-draft --offered "$d/menu" \
  --draft "$d/menu" --checkpoint "$d/draft")"

delivery_for_mira() {
  operation="$1"
  shift
  python3 -m premisewire delivery "$operation" "$d/desk.db" \
    --case reviewtool --reviewer mira "$@"
}
open_report() {
  delivery_for_mira "$1" --request report-7 --checkpoint "$d/draft" \
    --feed "$d/feed.json" --pending "$d/pending.json" --packets "$d/packets.json"
}
delivery_for_mira enqueue --request report-7 --slots "$d/slots" \
  --expected "$(cat "$d/expected.txt")" --digest "$pin"
unset pin
open_report deliver > /dev/null
delivery_for_mira outbox
open_report read
```

The outbox now contains one `accepted` request. The first worker can discover the arrival even though the reply was discarded. While the queue is current, Mira can open the report. Now simulate confirmation of Audit, the neighboring ticket. The saved file for Brief is unchanged.

```sh
python3 -c 'import json,sys; r=json.load(sys.stdin)[1]; print(json.dumps([{"id":r["id"],"ticket":r["ticket"]}]))' < "$d/pending.json" |
  python3 -m premisewire observer confirm-display "$d/desk.db" \
    --case reviewtool --reviewer mira --shown - > "$d/confirmation"
if open_report read > "$d/withheld"; then
  exit 1
else
  test "$?" -eq 2
  test ! -s "$d/withheld"
fi
delivery_for_mira receipt --request report-7 |
  delivery_for_mira acknowledge --request report-7 --receipt -
delivery_for_mira outbox
delivery_for_mira arrivals
```

Expect a checkpoint error on stderr and zero answer bytes. The sender still recovers the receipt and closes the request. The outbox is empty. The inbox retains one `acknowledged` entry. The arrival, opening the report and closing the request never confirm a display. The example leaves the disposable desk under `$d` on your machine.

## Python

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs

with TemporaryDirectory() as tmp:
    host, notes = _write_case(Path(tmp) / "desk", "mira")
    route = {key: host[key] for key in ("database", "case_id", "reviewer")}
    files = {key: host[key] for key in ("feed", "pending", "packets")}
    files["checkpoint"] = Path(tmp) / "draft"
    slots = [dict(id="brief", field="status")]
    menu = review_refs(slots, **host)
    pin = save_review_draft(files["checkpoint"], canonical(menu), menu)
    sender = ReviewDelivery(**route)
    sender.enqueue("report-7", slots=slots, expected=host["expected"], digest=pin)
    ReviewDelivery(**route).deliver("report-7", **files)

    restarted = ReviewDelivery(**route)
    [job] = restarted.outbox()
    request = job["request"]
    assert job["state"] == "accepted"
    assert restarted.read(request, **files)[0]["id"] == "brief"
    _change("revoke", host, notes)
    try:
        restarted.read(request, **files)
    except WireError:
        pass
    else:
        raise AssertionError("revoked report was readable")
    restarted.acknowledge(request, restarted.receipt(request))
    assert restarted.outbox() == [] and len(restarted.arrivals()) == 1
```

[Node.js receivers](../integrations/node/README.md#recover-a-local-review-delivery) can recover a receipt and open a report using the same local file. Python owns mutations.

## How to recover

| State | What it means | What to do |
| --- | --- | --- |
| `pending` | The host registered its intent. No inbox arrival has committed. | Retry `deliver` with the original files. Restore temporarily missing files or `cancel` this request if permanently obsolete. |
| `accepted` | An arrival committed. Its reply might have been lost. | Call `receipt` and `acknowledge`. Neither needs a draft or live evidence. |
| `acknowledged` | The sender closed its obligation. | Keep the row for retries. `receipt` remains available. |
| `cancelled` | The host retired a pending request. | This request stays closed. A new proposal needs its own ID. |

- `status(request)` and the state-changing calls other than `deliver` return `{request, state, id}`. `deliver` and `receipt` return `{format, request, id}` with format `premisewire/review-arrival/1`. The identifier is the lowercase SHA-256 digest of canonical JSON `["premisewire/review-delivery/1", request, case_id, reviewer, expected, digest, slots]`. Anyone with the inputs can compute it. Acknowledgement requires a matching arrival in this database.
- `outbox` lists pending and accepted rows. `arrivals` lists accepted and acknowledged rows. Both filter by case and reviewer and sort by request ID. Use `after` for an exclusive cursor and `limit` for 1–256 rows, default 64. Pages are separate snapshots. Start a new scan from the beginning to pick up earlier IDs inserted during a scan.
- `enqueue` pins the current publication, independently obtained [draft digest](review-checkpoint.md) and ordered [fields](review-refs.md). It defers verification of draft contents and tickets to delivery. An exact retry returns the stored state. A change to any bound input requires a new request. Use a database-wide unique ID matching `[a-z][a-z0-9_-]{0,47}`. Two IDs can create two arrivals for the same draft.
- CLI `--slots` takes a host file up to 65,536 bytes, with up to 512 distinct fields across 256 notes. `--receipt` takes a file or standard input (`-`) up to 1,024 bytes. `deliver` and `read` take all four host paths. A historical receipt can also be obtained with `receipt` alone. Withhold all fields on errors and check the stored state before retrying after an uncertain outcome.

## Guarantees and limits

The host authenticates the reviewer. It keeps the database location and the mapping from requests to input files across restarts. A model cannot select either the route or the expected answers. Keep directories private and protect the database against substitution and rollback. An interrupted save before enqueue still requires the host's independently retained pin. Protect the entire [checkpoint directory](review-checkpoint.md), including staging files.

An arrival is one committed database entry. Receipt recovery after acceptance works even without the input files. First delivery validates the files and then rechecks every bound ticket and the publication inside the transaction that records the arrival. Cancellation competes in that same database. Reads require both an arrival and current evidence. Access can change again immediately after the final snapshot. Check at the point of use and never use a saved response to authorize another operation.

The new table keeps routing, field names, order, digests and state for the lifetime of the database. It stores no answer values, raw tickets, paths or draft tokens. Other tables and input files still contain private evidence. Protect backups and account for metadata retention. Removing the history or restoring an old database can allow a duplicate. An external message, UI display or action needs its own delivery and deduplication scheme.

See the [recovery study](../experiments/delivery/RESULTS.md), [writer ordering experiment](../experiments/delivery/contention.md) and [worker tests](../tests/test_review_delivery_workers.py).
