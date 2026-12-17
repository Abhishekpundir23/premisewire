# What changed since the last display?

A release failed at R3. The reviewer returns at R5 and sees another failure. The build passed at R4. The review instruction still says to check the verdict, but the recovery and subsequent failure deserve a fresh look. An audit note about whether the R1 receipt is current has a different answer. That receipt stayed obsolete, so its existing review can remain open without another flag.

## Try it offline

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m examples.review_updates_demo > updates.html
```

Open `updates.html`. Compare **Release brief** with **Audit record**, then choose **Mark as seen**. All three reviews stay open. Select R6 and R7 to see how an outage and a recovery each require attention. The page uses simulated records and writes nothing to disk.

## Replay R5 after R3

The following fixture simulates two independent inputs. The collector supplies the feed. The host supplies the saved notes and last display checkpoints. This example pins the expected fixture digest in advance.

```sh
set -eu
d="$(mktemp -d)"
PYTHONPATH=src python3 -m examples.review_updates_demo --emit feed > "$d/feed.json"
PYTHONPATH=src python3 -m examples.review_updates_demo --emit notes > "$d/notes.json"
PYTHONPATH=src python3 -m premisewire observer review-updates "$d/feed.json" \
  --case desk --expected ad44f0ad1d74a2515f64a0640458485d2061a1df5dffea6d6913effe9269fdf1 \
  --notes "$d/notes.json" || test "$?" = 1
```

The last command prints an ordered JSON array. The three actions are `ask`. Their attention labels are `new`, `open`, `new`. Exit 0 means every note can stay. Exit 1 means one or more unresolved notes, even when all are already open. Exit 2 indicates an error with no partial array. Either file can be read from standard input with `-`, one at a time. Each file has an 8 MiB limit.

## Save only what was displayed

Use the six [batch note fields](review-batch.md#integrate-with-a-host) and add two required fields to every record.

| Field | What to supply |
| --- | --- |
| `instance` | A host-assigned ID for this lifetime of the note. Use the same syntax as `id`. Assign a fresh instance when replacing a note, even if its other fields match. |
| `seen` | JSON `null` for a first display, a replacement or lost state. Otherwise pass the exact `checkpoint` returned for this reviewer's last successfully displayed row. |

Submit 1 to 256 rows with distinct IDs for one case. Keep checkpoints private and separate by reviewer, case, note ID and instance. Only advance a checkpoint after the corresponding row has actually been shown. A request that timed out, a hidden row or an item on another page should keep its earlier checkpoint. Prevent a delayed acknowledgement from overwriting a newer one. If a display cannot be confirmed, allow the flag to repeat.

The Python example simulates showing the entire queue, then reading the same revision again. Run from the checkout with the package installed or `PYTHONPATH=src`. The [Node.js reader](../integrations/node/README.md#what-changed-since-the-last-display) accepts the same stored records.

```python
from examples.review_updates_demo import fixtures
from premisewire import canonical
from premisewire.recheck import review_updates

feed, notes = fixtures()
expected = "ad44f0ad1d74a2515f64a0640458485d2061a1df5dffea6d6913effe9269fdf1"
rows = review_updates(feed, case_id="desk", expected=expected, notes=notes)
print(canonical(rows))

# In this example the host has confirmed display of all three rows.
shown = {row["id"]: row["checkpoint"] for row in rows}
again = [dict(note, seen=shown[note["id"]]) for note in notes]
repeat = review_updates(feed, case_id="desk", expected=expected, notes=again)
assert [r["attention"] for r in repeat] == ["open", "open", "open"]
```

## Two time windows

The fields `id`, `action`, `reason` and `changed` retain the [original review semantics](recheck.md#what-the-host-can-do). They cover the whole history from the original note. The new `attention` field describes activity since the previous display. It never closes an item or grants permission to answer it.

| Attention | Meaning |
| --- | --- |
| `clear` | The original review returns `retain`. |
| `new` | An unresolved item has no prior display, its grant or confirmation differs, a selected field changed during the interval, or the interval crossed into or out of an outage. |
| `open` | The follow-up remains unresolved with no new trigger. Keep the row visible. |

A change in a selected field counts even if it reverses before the reviewer returns. Compare receipt currency to the original question's baseline throughout. A gap can leave a note interrupted long after the collector recovers. A later selected change can make the row new again without disclosing any field names when the original reason is `interrupted`. The reader can only compare permissions supplied at the two displays.

## What a checkpoint proves

The `checkpoint` contains `grant`, `confirmed`, `revision`, `digest` and `tag`. For an eligible display, revision and digest identify the verified target. The tag is the lowercase SHA-256 of the following canonical UTF-8 JSON array with the named values substituted, sorted object keys, no spaces and no trailing newline.

```text
["premisewire/review-display/1",id,instance,opening,baseline,select,grant,confirmed,revision,digest]
```

A tag detects accidental changes to the record or its attachment to another note. Anyone with the inputs can recompute it. The host must authenticate the stored metadata and keep control of display acknowledgement. It must also supply an independently trusted current target digest.

An eligible row must match its saved opening and any previous verified display prefix. A fork, rollback behind that display, invalid checkpoint or duplicate ID rejects the entire call. A grant change between two eligible displays still requires the prefix check.

With insufficient permission or missing or mismatched confirmation, the reader skips evidence for that note. It returns a checkpoint with null revision and digest. If the entire queue is withheld, the CLI never opens the feed. During such a display the reader cannot validate a previous feed prefix. **Maintain a separate, monotonic [observer head](observer.md) across access changes.** When access returns, the withheld checkpoint alone cannot rule out a rollback to a point after the note's opening. Preserve the original opening, baseline and confirmed scope separately.

The checker has no storage, delivery or acknowledgement side effects. The [four-policy comparison](../experiments/review_updates/RESULTS.md) measures repeated flags and missed activity under simulated displays.

## Share confirmed displays between workers

The [local review desk](review-desk.md) stores the last confirmed display for a reviewer in the existing observer database. Use it to confirm just the rows that reached the screen and reject late acknowledgements after a newer publication.
