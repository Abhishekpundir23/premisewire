# Was a conflict ever available to read?

A meeting looks ready. The venue says the room is closed, then withdraws the message. An assistant deciding whether to reopen the booking needs to distinguish three histories. Try all three in the offline viewer. Run from the checkout with the package installed and open `visibility.html`.

```sh
python3 -m examples.visibility_demo > visibility.html
```

| What the receiver saved | Recorded answers | Was there a conflict? |
| --- | --- | --- |
| Two separate commits | Ready → conflict → ready | Yes |
| One commit containing both messages | Ready → ready | No |
| Snapshots with a gap in the log | Ready → ready | Unknown |

The full event history and both snapshot digests are identical in all three cases. Only the receiving system can tell us how it published the messages. A commit makes a decision available to read. Establishing whether someone actually read it requires a separate record.

## Verify a report

Use the same trusted opening, closing history, goal and receiver boundaries when checking the report. Each verification prints the checked report. Changing `separate.json` to `together.json` just for verification causes a mismatch.

```sh
dir=examples/visibility
for mode in separate together gap; do
  premisewire visibility "$dir/before.pw" "$dir/after.pw" meeting.ready \
    "$dir/$mode.json" > "$mode-report.json"
  premisewire verify-visibility "$dir/before.pw" "$dir/after.pw" meeting.ready \
    "$dir/$mode.json" "$mode-report.json"
done
```

The two documents must share a policy. Each writer's opening events must be a prefix of its closing events. Supply a JSON array of groups. For example, `[{"kind":"commit","events":["venue:2","venue:3"]}]` means the correction became available at the same instant as the announcement. Use `gap` when only the surrounding snapshots are known. Every new ID must appear exactly once in a nonempty group, in sequence for that writer. Within a group, different writers can appear in either order. Output sorts by writer and numeric sequence within each group. Use `[]` for an unchanged history.

## Record boundaries automatically

Python's SQLite replica journals each nonempty local write or incoming merge in the same transaction as the events. An ignored duplicate adds no step. Save a digest when the application accepts a snapshot, then ask for changes since that point.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from premisewire import Replica, digest, pack, parse, verify_visibility

directory = Path("examples/visibility")
opening = parse((directory / "before.pw").read_text())
closing = parse((directory / "after.pw").read_text())
policy = opening[0]
writers = list(policy.sources)
with TemporaryDirectory() as root:
    receiver = Replica(Path(root) / "meeting.db", policy)
    receiver.receive(pack(*opening), writers=writers)
    pin = digest(policy, receiver.snapshot())
    receiver.receive(pack(*closing), writers=writers)
    report = receiver.visibility("meeting.ready", since=pin)
    before, after, groups = receiver.observations(since=pin)
    checked = verify_visibility(before, after, "meeting.ready", report, boundaries=groups)
    print(checked["findings"]["conflict"], checked["steps"][0]["interior"])
```

Expect `no ['conflict']`. The interior shows a hypothetical conflict if messages were published separately. For other stores, call `trace_visibility(before, after, goal, boundaries=groups)` directly with two `(policy, events)` pairs.

Each call to `observations` reads both snapshots and the journal in one transaction. Omit `since` to start empty. A supplied digest must match an established boundary, including the end of a gap. A digest inside a commit or gap is rejected. Two calls can read different versions if a writer commits between them. To pin one view, compute and verify against the same saved inputs.

Opening an older database adds a table. Unrecorded runs of events remain gaps. Each journal row stores two arrival numbers and a 32-byte checksum covering the range and events. Overlaps, bad checksums and discontinuous event numbers fail the read. Protect the database, permissions, snapshot pins and journal independently. Anyone able to replace the trusted log can change its account of publication. Reports expose event IDs, timing order, digests and decisions. Share them only with authorized readers.

## Read the findings

- `changed` asks whether the recorded verdict ever differed from the opening.
- `returned` asks whether any earlier verdict appeared again after a different one.
- `conflict` includes the opening and all recorded endpoints.
- `evidence_only` requires one known commit that changed the question's active receipt facts while keeping the verdict. A gap cannot establish adjacency.
- Each finding is `yes` when demonstrated. Otherwise it is `no` for a complete record and `unknown` if any gap remains. This rule deliberately leaves some negative answers unresolved.
- `evidence_changed` compares just the opening and closing receipt facts. A step's `change` compares its own endpoints, giving verdict changes priority over evidence changes. A withdrawal in the same commit can cancel a new fact.

A step's `interior` lists distinct hypothetical verdicts at strictly intermediate writer prefixes. This includes all orders preserving each writer's sequence within the group. A single event has no interior. The 2,048-event history limit applies. The product of each active writer's group length plus one must fit 4,096 positions for interior analysis. Up to 8,192 interior positions are evaluated across the report. A larger group gets `null` and consumes no budget. Skipping that calculation leaves the recorded findings intact.

For an unknown delivery order with one event per publication, use [changes](changes.md). For another runtime, see [Node.js verification](../integrations/node/visibility.md). The [comparison](../experiments/visibility/RESULTS.md) measures disagreements, unanswered questions and the costs of replay.
