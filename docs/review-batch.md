# Review a queue after a rerun

Six people wrote notes about one release. A rerun replaces the test report. Which notes need attention? The desk verifies the history once, then checks each note against its own original evidence, permission and confirmation.

## Try the desk

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m examples.review_batch_demo > review-desk.html
```

Open `review-desk.html`. The page uses simulated decisions and works offline.

1. At **New receipt**, select **QA handoff** and **Archive entry**. Both date from R2. The handoff said receipt 2 was current. It no longer is. The archive said receipt 1 was obsolete, which remains true.
2. At **Restored**, inspect **Release brief**. The checks now pass again. A failure at R4 still matters to a note that reported the earlier verdict.
3. Compare **Outage** and **Reconnected**. The first needs another observation. The second has an observation but the gap still breaks continuity.
4. Select **No confirmations**. Even a known change stays undisclosed. The host needs the caller's choice before comparing evidence.

## Run the same six checks

The following commands use the default desk at R3. The example pins that fixture's digest in advance. Keep the directory for the [Node.js example](../integrations/node/README.md#review-a-queue-of-notes).

```sh
set -eu
d="$(mktemp -d)"
PYTHONPATH=src python3 -m examples.review_batch_demo --emit feed > "$d/feed.json"
PYTHONPATH=src python3 -m examples.review_batch_demo --emit notes > "$d/notes.json"
PYTHONPATH=src python3 -m premisewire observer recheck-batch "$d/feed.json" \
  --case desk --expected 30417efb57300867b1e06e855593210a851c6a6ea99b6210fefde62bbf8c2beb \
  --notes "$d/notes.json" || test "$?" = 1
```

The CLI prints one ordered JSON array. It exits 0 when all notes can stay, 1 when any require attention and 2 on invalid input or a verification error. The example accepts exit 1 for this mixed queue. Use `-` for at most one of the two files. Supply a canonical [observer feed](observer.md) and a JSON array of notes. Each file is limited to 8 MiB.

| Note | Action | Reason | Changed fields |
| --- | --- | --- | --- |
| brief | retain | unchanged | |
| receipt | ask | changed | receipt_current |
| archive | retain | unchanged | |
| handoff | ask | changed | receipt_current |
| partner | deny | denied | |
| support | ask | unconfirmed | |

To call the same reader from Python, run the following from the checkout with the package installed or `PYTHONPATH=src`.

```python
from examples.review_batch_demo import fixtures
from premisewire import canonical
from premisewire.recheck import assess_reviews

feed, notes = fixtures(3, "standard")
expected = "30417efb57300867b1e06e855593210a851c6a6ea99b6210fefde62bbf8c2beb"
rows = assess_reviews(feed, case_id="desk", expected=expected, notes=notes)
print(canonical(rows))
```

## Integrate with a host

Use one case and one independently trusted target digest. Never copy permission, confirmation, opening metadata or the expected digest from an incoming feed. A digest obtained from that same delivery cannot authenticate its contents. Only the trusted host should receive the whole queue.

Send 1 to 256 records as a list. Each record needs exactly these six fields.

| Field | Host record |
| --- | --- |
| `id` | Unique within this queue. Match `[a-z][a-z0-9_-]{0,47}` in full. |
| `opening` | The saved observer head with `case`, `revision`, `digest` and `fingerprint` at the time of the note. It must refer to an available observation. |
| `baseline` | The original question's capture fingerprint, present at or before that opening. |
| `select` | The original fields covered by the note, encoded as `status`, `receipt` or `both`. |
| `grant` | Current permission to compare this note. Use `none`, `status`, `receipt` or `both`. |
| `confirmed` | The caller's independently recorded choice, or JSON `null` if missing. In Python use `None`. |

The result for each note has `id`, `action`, `reason` and `changed`. See the [decision table](recheck.md#what-the-host-can-do) for the exact order of checks. Only `changed` as a reason discloses field names, in the order `receipt_current`, `status` when both differ. The result excludes their values.

- All host records must be well formed. A partial grant cannot narrow the original request. Denied, unconfirmed and mismatched records never enter the comparison, even if another note has permission.
- If every record stops at permission or confirmation, the reader skips the feed entirely. Such results give no evidence of its validity or of the records' membership in it.
- Otherwise the reader verifies one snapshot, checks each eligible opening against that exact prefix and finds its original baseline. A bad final opening, a missing baseline or a fork rejects the entire call. Discard the queue on error. There are no partial results.
- A retained note may stay on file. No row authorizes sending an answer. The host still needs fresh evidence, permission and confirmation for a new turn. An offline snapshot can miss later events.

The [comparison study](../experiments/review_batch/RESULTS.md) measures repeated checks, per-note independence and the cost of full-history verification.

## Returning to the queue

Use [review updates](review-updates.md) to distinguish an existing unresolved request from new activity since the last display. A recovery between two identical instructions can require another look.
