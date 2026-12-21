# Follow several decisions after a correction

A warehouse cancels a reservation during a recount and then restores it. The packing and dispatch assistants both depend on that reservation. The email receipt needs only a cleared payment.

If the warehouse saves twice, packing and dispatch lose support and regain it. If it saves both changes together, the two decisions keep their support but have new evidence. If the save history is incomplete, the reviewer can verify the new evidence and leave the intervening decisions unresolved.

Run the example from the checkout with PremiseWire installed. Open `watch.html` locally.

```sh
python3 -m examples.watch_demo > watch.html
```

## Keep a running view in Python

The host supplies a checked [journal](journal.md) and 1–128 distinct, declared, unsigned goals. The view tracks relevant rules on all paths to those goals, including paths that may only become active later. Each update returns a new view and an interval report. Readers can continue using the old view with its original pin.

```python
from pathlib import Path
from premisewire import Journal, Watch, parse, receipt

policy, events = parse(Path("examples/watch/order.pw").read_text(encoding="utf-8"))
opening = [{"kind": "commit", "events": [e.id for e in events[:3]]}]
corrections = [{"kind": "commit", "events": [e.id]} for e in events[3:]]
saved = Journal(policy, "orders", events[:3], boundaries=opening)
end = Journal(policy, "orders", events, boundaries=opening + corrections)
goals = ["packing.ready", "dispatch.ready", "receipt.ready"]
previous = Watch(saved, goals)

# In this example the local fixture supplies the trusted closing pin.
data = end.update(previous.pin)
current, report = previous.advance(data, target=end.pin)
assert report["answers"]["dispatch.ready"]["findings"]["returned"] == "yes"
assert report["answers"]["receipt.ready"]["evidence_changed"] is False
assert report["work"] == {"hashed": 1, "rules": 4}
for goal in goals:
    assert current.receipt(goal) == receipt(policy, events, goal)

# Independently verified cached events also work.
cached = end.update(previous.pin, cached=True)
_, second = previous.advance(cached, target=end.pin, cache=events)
assert second == report
```

For Node.js 22+, use the [independent reader](../integrations/node/watch.md). Both languages exchange the existing PWJ1 and PWC1 frames. The report is computed locally. A report from someone else does not establish that the underlying history was checked.

## Read the report

- `since` and `target` are the starting and closing publication pins. `events` counts every new message received, including unrelated ones. `complete` covers just this interval.
- `steps` preserves every recorded group, including gaps and groups with no relevant change. `changes` lists only goals with a different verdict or different active evidence. Its entries carry the closing `status` and a `change` of `verdict` or `evidence`. A verdict change takes precedence. An assertion and its withdrawal in one save cancel.
- `answers` contains every watched question. `before` and `after` give the endpoints. `evidence_changed` compares active evidence at those endpoints. A conflict in the middle can disappear completely from the closing receipt.
- `findings` follows the [visibility semantics](visibility.md). The checks cover a changed verdict, a return to an earlier verdict, a conflict including the opening, and a known save changing evidence alone. A gap keeps positive observations and changes unsupported negative findings to `unknown`. For hypothetical orders within a group use `current.journal.visibility(goal, since=previous.pin)`.
- `work.hashed` counts new assertions hashed for receipts, once per relevant assertion, even if withdrawn later in the same group. `work.rules` counts the logical rule evaluations needed for incremental processing, including both signs of each affected head. [Batch evaluation](watch-batch.md) reconstructs the same count from the recorded verdict transitions. A changed premise queues a head once per group. If its verdict stays the same, that path stops there. Neither count includes journal verification, initial indexing, copying data or serializing receipts.

## Recover after a restart

Keep the original goal list and the last acknowledged publication pin with the caller. For durable use, apply the frame through `JournalStore.apply` first. Only after a successful commit should a running reader call `previous.follow(saved_journal, target=trusted_pin)` with the returned journal. A reader starting over can use `Watch.replay(store.read(), goals, since=acknowledged_pin, target=trusted_pin)`. Both return the view and the report. Omitting `since` in replay starts from the empty journal. Save the new acknowledgment after the consumer has dealt with the report.

A repeated delivery at the current pin returns no new steps after checking its bytes. If the consumer lost the original report, recover it from the acknowledged pin. The host must handle side effects and duplicate acknowledgments.

The CLI reads a stored journal without modifying it. This example uses the release fixtures. The lab records a failure and a correction as separate saves.

```sh
d=examples/journal
db="$(mktemp -d)/reviews.sqlite"
start=$(premisewire journal pin release "$d/before.pw" "$d/before.json")
tip=$(premisewire journal pin release "$d/after.pw" "$d/after.json")
premisewire journal send release "$d/after.pw" "$d/after.json" |
  premisewire journal apply release "$d/before.pw" "$db" - --target "$tip"
premisewire journal watch release "$d/before.pw" "$db" release.ready blocker \
  --since "$start" --target "$tip"
```

## Costs and trust

A warm view avoids replaying past answers. Journal verification still copies indexes and checks the incoming frame. Cached instructions validate the supplied event cache. For repeated use, supply a [checked journal](journal-cache.md) with the exact closing events to avoid rebuilding the writer histories from a list. Reading SQLite and rebuilding a view after a restart still requires history. The [workload study](../experiments/watch/RESULTS.md) compares a warm view, a new view over an already checked journal, full evaluation and direct application logic. Its timings exclude SQLite.

A caller must independently authorize the policy, receiver, goals and target pin. A pin alone cannot authenticate a sender or establish freshness. Keep the expected pin separate from untrusted data. Reports expose publication order, event IDs and decision changes. Protect them accordingly. A new policy or receiver requires its own journal. Rebuild the view if the set of questions changes.
