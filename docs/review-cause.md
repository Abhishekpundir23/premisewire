# Explain the first change since a review

A build is failing. It also failed the last time Mira looked. Between those failures a rerun passed. The release assistant wants to tell the review assistant when the verdict first changed. The review assistant can check the claim using its own display record, permissions and verified build history.

## Try the handoff

From the checkout with Python 3.11 or later, run

```sh
PYTHONPATH=src python3 -m examples.review_cause_demo > cause.html
```

Open `cause.html`. Choose the previous display at R2 and then at R3. The first change moves from the recovery at R3 to the failure at R4. Choose **Receipt first** and compare the fields. Change the receiving agent's display or access. It rejects a message prepared under the earlier conditions.

The interactive page replays computations performed on synthetic data when the page was generated. For a live check between two processes, run the following commands from the checkout.

```sh
set -eu
export PYTHONPATH=src
d="$(mktemp -d)"
pin=5612a69ffd6bd438110ee2a08ee9aa1b90e031ce8163fdafc36d22b4a4332aff
python3 -m examples.review_cause_demo --emit feed > "$d/feed.json"
python3 -m examples.review_cause_demo --emit note > "$d/note.json"
python3 -m premisewire observer explain-review "$d/feed.json" --case handoff \
  --reviewer mira --expected "$pin" --note "$d/note.json" > "$d/cause.json"
python3 -m premisewire observer verify-cause "$d/feed.json" --case handoff \
  --reviewer mira --expected "$pin" --note "$d/note.json" --packet "$d/cause.json"
```

Only `cause.json` travels between agents. For convenience the local example uses the same simulated host inputs on both sides. Each real receiver must supply the current digest, reviewer, case and complete note from its own trusted source. The message cannot choose any of those values. Verify before showing a claim. Discard rejected messages.

The result contains `"attention":"new"` and the following cause.

```json
{"fields":{"status":["refuted","supported"]},"kind":"change","revision":3}
```

The pair is the earlier and later value at the reported boundary. The final verdict at R5 remains refuted. A receiving agent must never treat the reported pass as the current build status.

The CLI prints one canonical JSON line and exits 0 for any successful calculation or verification, including a withheld comparison. An invalid input or disagreement exits 2 with a diagnostic on stderr and no result. One of the feed, note, pending record or packet can use `-` for stdin. A note or pending file may use up to 4,096 bytes.

## Call from Python

```python
from examples.review_cause_demo import fixtures
from premisewire import WireError, canonical
from premisewire.review_cause import explain_review, verify_review_cause

pin = "5612a69ffd6bd438110ee2a08ee9aa1b90e031ce8163fdafc36d22b4a4332aff"
host = dict(case_id="handoff", reviewer="mira", expected=pin)
feed, note = fixtures()
wire = canonical(explain_review(feed, note=note, **host)).encode()
local_feed, local_note = fixtures()
checked = verify_review_cause(wire, local_feed, note=local_note, **host)
assert checked["cause"]["revision"] == 3
assert checked["cause"]["fields"] == {"status": ["refuted", "supported"]}

withdrawn = dict(local_note, version=2, grant="none")
try:
    verify_review_cause(wire, None, note=withdrawn, **host)
except WireError:
    pass
else:
    raise AssertionError("the original message survived a withdrawal")
```

The [Node.js reader](../integrations/node/README.md#verify-the-cause-of-a-review-flag) uses the same bytes. A stateless note contains the eight [review update fields](review-updates.md) and `version`. Supply `id`, `instance`, `opening`, `baseline`, `select`, `confirmed`, `grant`, `seen` and `version`. Use `seen: null` for an initial display. Otherwise use the checkpoint from the last confirmed display for this reviewer and note instance. The host maintains a positive integer version up to 9007199254740991 and increments it on replacement, access changes and confirmation changes. A stateless reader cannot tell if the host supplied an obsolete but internally consistent record.

## Use a pending desk ticket

The [shared desk](review-desk.md) stores the previous display and current grant on one machine. The trusted host can check a prepared row before it is shown. The receiver gets the message through its delivery channel and the pending ID and ticket separately through its host. Keep tickets out of the message and public logs.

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
host = dict(case_id="desk", reviewer="mira", expected=pin)
with TemporaryDirectory() as directory:
    path = Path(directory) / "review.db"
    TrackedTurnStore.create(path)
    RunObserver(path).apply(feed, case_id="desk", expected=pin)
    sender = ReviewDesk(path)
    row = sender.prepare(feed, notes=notes, **host)[0]
    pending = dict(id=row["id"], ticket=row["ticket"])
    wire = canonical(sender.explain_pending(feed, pending=pending, **host))
    reader = ReviewDesk(path)
    result = reader.verify_pending_cause(wire, feed, pending=pending, **host)
    assert result["cause"]["revision"] == 2
    # Simulate a successful display after verification.
    saved = reader.confirm(case_id="desk", reviewer="mira", shown=[pending])
    assert saved == [{"id": "brief", "outcome": "saved"}]
```

For either CLI command replace `--note NOTE` with `--database DB --pending FILE`. The pending file contains one object with exactly `id` and `ticket`. The desk checks the record before and after verifying the evidence outside its database lock. A publication, permission change or confirmation during that check invalidates the pending operation.

A successful verification leaves the record untouched. Recheck authorization before displaying anything. Confirm only rows actually shown. Preparing the same already confirmed row at the same publication and version returns the same ticket. It stays confirmed and both pending operations reject it. Always publish withdrawals explicitly and block stale responses while a withdrawal is in progress.

## Wire contract

A `premisewire/review-cause/1` packet contains exactly four fields. The verifier accepts canonical UTF-8 JSON as text or bytes with at most one optional trailing LF and a total limit of 1,024 bytes. It returns the independently recomputed object only on exact byte agreement.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/review-cause/1` |
| `context` | Lowercase SHA-256 of canonical UTF-8 JSON for `[format, case_id, expected, reviewer, note]`, with no newline |
| `attention` | The [review update](review-updates.md) result of `new`, `open` or `clear` |
| `cause` | The first applicable explanation below, or JSON null for `open` and `clear` |

For a new flag, apply the following rules in order.

1. If the grant or confirmed choice differs from the previous display, send only `{"kind":"access"}`. If the first display lacks permission or a matching confirmation, send only `{"kind":"withheld"}`. A currently withheld comparison does not open the feed. A newly allowed comparison still verifies the feed before deciding attention.
2. Start at the prior display revision or the opening if this is the first display. Walk adjacent observations in the independently pinned [feed](observer.md). Stop at the first relevant boundary. Report the one-based revision of the second observation. A move into an outage gives `lost` and a recovery gives `restored`, each with just `kind` and `revision`. Never compare field values across a gap.
3. On a selected change, report `kind` equal to `change`, the `revision` and a `fields` object containing only selected fields that changed at that same boundary. Each value is an ordered pair. `status` is the build verdict. `receipt_current` compares each observation's receipt to the note's original baseline. A display never resets that baseline.

The context hash detects mismatches. Anyone with the inputs can calculate it. It provides no sender authentication, secrecy, proof of human attention or authority to deploy. Restrict packet access because a packet can reveal the revision, attention and permitted values. The receiver needs the trusted history locally for any eligible comparison. If the application only needs the answer locally, it can compute it without sending a message. [See the size and verification measurements](../experiments/review_cause/RESULTS.md).

## Verify several packets together

A trusted host can [check a queue](cause-queue.md) of up to 256 packets against one build history in Python, Node.js or the CLI. A missing packet or a mismatch anywhere rejects the entire queue. The shared desk can also check a set of pending tickets before and after verification.
