# Review overnight corrections together

A ferry operator receives eight updates while the operations desk is offline. A shared channel closure affects all routes. A berth closure affects one. A reviewer needs the whole sequence, including a pause that was already lifted by morning.

Generate the example from an installed checkout and open the local file in a browser.

```sh
python3 -m examples.watch_batch_demo > ferries.html
```

## Keep the actual save history

Batch evaluation is a local choice made **after** the journal passes verification. It keeps every recorded publication. A closure saved separately from a reopening can show up as an interruption even if every route is ready at the end. If the publisher recorded both messages in one atomic save, the reviewer can check only that save's endpoint. A recorded gap leaves unobserved positions uncertain.

Use the same [watch](watch.md) and trusted target with any of the three strategies. The default is `auto`. This example uses a local fixture to supply trusted inputs.

```python
from examples.watch_batch_demo import GOALS, _replay
from premisewire import Journal, Watch, parse

data = _replay()["channel"]
policy, events = parse(data["source"])
groups = data["opening"]
start = Journal(policy, "ferries", events[:5], boundaries=groups)
overnight = [{"kind": "commit", "events": [e.id]} for e in events[5:]]
end = Journal(policy, "ferries", events, boundaries=groups + overnight)
saved = Watch(start, GOALS)

# The reviewer can inspect the plan if it already has a checked local copy.
plan = saved.plan(end, target=end.pin)
assert plan == {"publications": 8, "rules": 12, "potential": 96, "strategy": "batch"}

frame = end.update(saved.pin)
current, report = saved.advance(frame, target=end.pin)
assert len(report["steps"]) == 8
for method in ("batch", "incremental"):
    other, comparison = saved.advance(frame, target=end.pin, strategy=method)
    assert comparison == report
    assert all(current.receipt(g) == other.receipt(g) for g in GOALS)
```

Pass the same keyword to `follow` on a checked local journal or `Watch.replay` when recovering from storage. The [CLI](watch.md#recover-after-a-restart) accepts `--strategy auto`, `--strategy batch` or `--strategy incremental` on `premisewire journal watch`. The [Node.js reader](../integrations/node/watch.md) accepts a `strategy` option. The strategy never travels in the frame. Changing methods on the next update needs no migration.

## How it chooses

- **Incremental** checks a rule group only if the status of a direct premise changes. It can stop early when downstream answers remain unchanged.
- **Batch** represents positive and negative support across publication endpoints as two bit sets per atom. Bit zero stands for the opening. Bit one stands for the first save, and so on. A rule evaluates its premises at all positions together. A conflict blocks the use of either sign for that position. The reviewer retains the last state for later updates.
- **Auto** counts which rules each publication could affect, before computing any verdicts. It chooses batch for at least eight publications when that count averages at least eight rules per publication and totals at least four times the watched rule count. Otherwise it chooses incremental.

The plan counts rules on all watched paths. `potential` is a sum of upper bounds, with shared paths counted once per publication. A withdrawal refers to the original input. An inactive path or a duplicate assertion can increase potential without changing a verdict. The plan must use a checked extension of the same receiver history.

The [report](watch.md#read-the-report) stays identical. Its `work.rules` value describes how many rule checks the incremental method needs. Batch recovers that count from the transitions in its bit sets, while evaluating each watched rule across all positions in a single pass. Keep the plan separate from the verified report. Neither counter measures elapsed time.

## When to override

For a long delivery that repeatedly changes shared inputs, try batch. For a short or sparse delivery, try incremental. Automatic selection chose the slower method on 7 of 18 synthetic schedules in one Python run. The [Python study](../experiments/watch_batch/RESULTS.md) and [Node.js measurements](../experiments/watch_batch/PEERS.md) include the cost of choosing. The timings exclude database reads, network transfer and construction of the original watch.

All modes require an independently trusted closing pin. A plan provides no authentication or authority to act. Use [full visibility](visibility.md) if you need hypothetical orders within each publication.
