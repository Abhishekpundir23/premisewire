# Check a queue of review explanations

Mira and Jo both saw the same failed build. The next pass matters to both of them. A delivery bug copies Mira's explanation into Jo's slot. Their verdict changes look identical. The receiver still rejects the queue because each message is bound to the reviewer and display that produced it.

Use one queue when a **trusted host** needs to check many messages about one build before dispatching any of them. Send each recipient only their authorized result. Anyone who can see the entire array can see other reviewers' selected changes. For a single message, use the [individual reader](review-cause.md).

## Try it offline

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m examples.cause_queue_demo > queue.html
```

Open `queue.html`. Select Jo's row, choose **Duplicate**, then **Rebuild and verify**. Try **Access revoked**. Rebuilding under the new grant returns an access notice for that row and keeps the other rows unchanged. The page replays precomputed simulations. The commands below run the actual reader.

## Send and verify four explanations

The example uses simulated reviews for three people. The sender and receiver use the same local fixtures for convenience. In a real workflow the receiver must obtain its case, current digest, reviewer records and order independently. Only the array of explanations travels between the two hosts.

```sh
set -eu
export PYTHONPATH=src
d="$(mktemp -d)"
pin=3ce25849a6954f8f137f8cf44ec3dd9091f9e84085c074e9f8a5fcf0f1e8a81c
python3 -m examples.cause_queue_demo --emit feed > "$d/feed.json"
python3 -m examples.cause_queue_demo --emit reviews > "$d/reviews.json"
python3 -m premisewire observer explain-reviews "$d/feed.json" \
  --case queue --expected "$pin" --reviews "$d/reviews.json" > "$d/packets.json"
python3 -m premisewire observer verify-causes "$d/feed.json" \
  --case queue --expected "$pin" --reviews "$d/reviews.json" --packets "$d/packets.json"
```

An accepted queue prints one canonical JSON array and exits 0. The four attention labels here are `new`, `new`, `new` and `open`. A bad input or any mismatch exits 2, writes a diagnostic to stderr and leaves stdout empty. One of the feed, queue metadata or packets can use `-` for stdin. The CLI accepts up to 1 MiB for the private review or pending list, 256 KiB for the array of messages and the standard [feed limit](observer.md) for the build history.

## Use Python or Node.js

```python
from examples.cause_queue_demo import fixtures
from premisewire import WireError, canonical
from premisewire.review_cause import explain_reviews, verify_review_causes

pin = "3ce25849a6954f8f137f8cf44ec3dd9091f9e84085c074e9f8a5fcf0f1e8a81c"
host = dict(case_id="queue", expected=pin)
feed, reviews = fixtures()
packets = explain_reviews(feed, reviews=reviews, **host)
local_feed, local_reviews = fixtures()
verified = verify_review_causes(
    canonical(packets), local_feed, reviews=local_reviews, **host
)
assert verified == packets
assert verified[0]["cause"] == verified[2]["cause"]
assert verified[0]["context"] != verified[2]["context"]

packets[2] = packets[0]
try:
    verify_review_causes(canonical(packets), local_feed, reviews=local_reviews, **host)
except WireError:
    pass
else:
    raise AssertionError("accepted another reviewer's packet")
```

The [Node.js sender and verifier](../integrations/node/README.md#verify-a-queue-of-review-causes) use the same ordered packets. The private `reviews` list contains between 1 and 256 objects with exactly `reviewer` and `note`. Each note has the [nine host fields](review-cause.md#call-from-python) including its own original receipt, selected fields, confirmation, current grant, instance, version and last display. One reviewer can have several notes. Different reviewers can have the same public note ID. A repeated reviewer and ID pair rejects the queue even when the instances differ.

## Work from the shared desk

When the desk already owns the last display, use private pending records instead of copying the notes out. Each record contains exactly `reviewer`, `id` and `ticket`. For either CLI command replace `--reviews FILE` with `--database DB --pending FILE`. Only the host has access to the database and tickets.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from examples.review_desk_demo import fixtures
from premisewire import canonical
from premisewire.observer import RunObserver
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

feed, notes = fixtures()
pin = "40a61339c6e99db603ea5f7ad32097cc65186701aca7da608a3284e408468427"
host = dict(case_id="desk", expected=pin)
with TemporaryDirectory() as directory:
    db = Path(directory) / "desk.db"
    TrackedTurnStore.create(db)
    RunObserver(db).apply(feed, **host)
    desk = ReviewDesk(db)
    pending = []
    for reviewer in ("mira", "jo"):
        row = desk.prepare(feed, reviewer=reviewer, notes=notes[:1], **host)[0]
        pending.append(dict(reviewer=reviewer, id=row["id"], ticket=row["ticket"]))
    packets = desk.explain_pending_reviews(feed, pending=pending, **host)
    reader = ReviewDesk(db)
    checked = reader.verify_pending_causes(
        canonical(packets), feed, pending=pending, **host
    )
    assert len(checked) == 2
    assert checked[0]["context"] != checked[1]["context"]
```

The desk takes a consistent snapshot of all pending records. It releases the database lock during feed verification, then checks the whole set again in one transaction. A changed publication, confirmation, replacement or withdrawal makes the affected ticket unusable. The caller receives no partial results. Unrelated changes to other tickets on the same publication can proceed. A successful check leaves all tickets pending.

**Before delivery**, recheck authorization. An update can arrive after the final database read. Publish withdrawals explicitly and block delivery while a change is pending. After display, use the [confirmation operation](review-desk.md) separately for each reviewer and only the rows actually shown. Repeating a successful verification while the context is unchanged remains valid. Verification neither deduplicates deliveries nor confirms that anyone read a note.

## Protocol and recovery

- The wire value is an ordered canonical UTF-8 JSON array of unchanged [v1 cause packets](review-cause.md#wire-contract). Supply text or bytes with at most one final LF. The 262,144-byte cap includes that LF. A sender can combine ordinary canonical packets by stripping their optional LF, inserting commas and enclosing the result in brackets. For `n` packets this adds `n + 1` bytes before the final LF.
- The receiver selects membership and order from its trusted queue. It validates all host records before reading evidence. It verifies the pinned history once per call if at least one row is eligible. If every comparison is withheld, it skips the feed entirely. A pending desk check still requires the current publication.
- The reader recomputes each packet and checks the full array byte for byte. Missing, repeated, reordered, stale and reassigned messages reject the delivery. A digest alone cannot authenticate the sender. A stateless reader depends on the host for current permissions and display records.
- On rejection, stop dispatch. Refresh the trusted records, omit already confirmed tickets from the new request, regenerate the correct messages and check the full replacement queue. A newly authorized request can have different membership. Never drop rows merely because the sender omitted them.
- If only the local answer matters, compute it directly. A message is useful when the host needs to verify exactly what a different agent claimed. See the [timing, allocation and byte comparisons](../experiments/cause_queue/RESULTS.md).
