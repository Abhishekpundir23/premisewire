# Did this answer change while I was away?

A dispatcher has a technician and enough stock to schedule a visit. A second inventory report disputes the shelf count. A driver also confirms supplies in the van. The final answer is **ready** either way.

If the dispute came first, readiness briefly became unknown. If the driver replied first, the van covered the visit throughout. A receiver deciding whether to reopen a work order needs to know which sequence it can establish.

Use `changes` for one question between two snapshots of a growing PremiseWire document. It has two modes.

- With a trusted arrival log, replay that sequence and classify every step.
- With just two snapshots, ask what holds in every possible order, some orders or none. Each sender's own messages stay in sequence. The result includes example orders you can replay.

## Try the meeting example

Install the package as in the [quick start](../README.md#run-it-in-a-minute). From the checkout, open the generated `meeting.html` in a browser. Choose **Final** after step four. Both agents agree the meeting can go ahead, though only one saw a conflict.

```sh
python3 -m examples.changes_demo > meeting.html
```

The [opening](../examples/changes/before.pw) contains rules only. In the [closing document](../examples/changes/after.pw) the desk reports a free slot, the venue confirms seats, announces a closure and withdraws it, and the host confirms attendance. There are 20 legal orders. Twelve encounter a conflict. Those counts describe possibilities. They give no estimate of real traffic.

```sh
d=examples/changes
premisewire changes "$d/before.pw" "$d/after.pw" meeting.ready > possible.json
premisewire verify-changes "$d/before.pw" "$d/after.pw" meeting.ready possible.json
```

The receiver supplies the trusted snapshots and the question. To replay one observation log, also supply the ordered JSON array of new event IDs to both commands. [Agent A](../examples/changes/agent-a.json) received the host confirmation third. [Agent B](../examples/changes/agent-b.json) received it last.

```sh
d=examples/changes
premisewire changes "$d/before.pw" "$d/after.pw" meeting.ready --order "$d/agent-a.json" > observed.json
premisewire verify-changes "$d/before.pw" "$d/after.pw" meeting.ready observed.json --order "$d/agent-a.json"
```

Verification returns the recomputed report and exits 0 on success. On a mismatch or malformed input it prints a diagnostic to stderr and exits 2. One input path may be `-` to read stdin. A report produced with Agent A's order fails verification with Agent B's order, even though the initial and final evidence is identical.

## Ask from Python

```python
from pathlib import Path

from premisewire import parse, trace_changes, verify_changes

root = Path("examples/changes")
before = parse((root / "before.pw").read_text())
after = parse((root / "after.pw").read_text())
goal = "meeting.ready"
report = trace_changes(before, after, goal)
checked = verify_changes(before, after, goal, report)
conflict = checked["findings"]["conflict"]
print(conflict["result"], conflict["count"], checked["orders"])  # sometimes 12 20

# Inspect two possible timelines. Neither witness is an observation log.
for order in (conflict["yes"], conflict["no"]):
    example = trace_changes(before, after, goal, order=order)
    print([step["status"] for step in example["steps"]])
```

Use [the Node.js reader](../integrations/node/changes.md) to check a canonical report in another process with a validated policy, both trusted snapshot digests and the corresponding events.

## Interpret a report

The `premisewire/changes/1` object identifies `before_snapshot`, `after_snapshot`, the unsigned `goal`, opening and closing statuses in `before` and `after`, the number of new `events` and the `mode` (`ordered` or `all`). `positions` counts the distinct combinations of per-writer prefixes considered, including the opening. `orders` and each matching `count` are decimal strings so large integers survive handoffs to JavaScript.

| Finding | When an order matches |
| --- | --- |
| `changed` | A message changes the verdict at least once. |
| `returned` | A verdict recurs after a different verdict. The opening answer, unknown and intermediate answers all count. |
| `conflict` | The goal itself is in conflict at any position, including either endpoint. Conflicting premises can instead leave a derived goal unknown. |
| `evidence_only` | At least one message changes relevant evidence while leaving the verdict unchanged. A separate step may also change the verdict. |

Each finding gives `result` (`always`, `sometimes` or `never`) and the first matching and nonmatching orders in `yes` and `no`. The tie breaker is lexicographic order of writer names at successive steps. Each writer has just one next message. A missing witness is `null`. An empty interval has one legal order, `[]`. A conflict already present at the opening can still be reported.

In ordered mode, `steps` lists each event ID, resulting status and change type. The types are `verdict`, `evidence` and `none`, in that precedence order. In all-orders mode, `steps` is `null`. The separate `evidence_changed` flag compares the **two endpoint sets** of active observations used by the [receipt implementation](../src/premisewire/receipt.py). It can be false even if a relevant observation appeared and was withdrawn. All input paths to the goal count, including inactive alternatives. A second observation supporting an already established fact changes the evidence. An unrelated message does not.

## What the receiver needs to trust

Both snapshots must have the same session, source permissions and rules. Every opening writer chain must be a prefix of its closing chain. Checkpoints may be interleaved differently across files. A merge, export or sorted packet can lose the original cross-writer delivery order. Preserve local arrival IDs separately if they matter. An ordered query requires each new ID exactly once in a sequence consistent with each sender.

The receiver must choose its own inputs and order mode. A valid report cannot prove who sent the evidence, that a supplied sequence really occurred or that no messages were omitted before collection. Authorize the reader before disclosing data. Reports omit evidence text but expose identifiers, verdicts and orders. These queries assume one evaluation per message. If an application publishes updates in indivisible groups, intermediate states inside a group may never have been visible to its users. Additional timing constraints between writers can also rule out some possibilities.

## Limits and implementation

An ordered query supports the document limit of 2,048 events. With no order supplied, the suffix can have at most 64 events and 4,096 positions. The position count is the product of one plus the new event count for each writer. Four writers adding four messages each give 625 positions. Thirteen writers adding one each give 8,192 and the query refuses the request. It never silently samples, sorts the writers into an assumed timeline or invents a negative answer. A real log or intermediate trusted snapshot can narrow the question. A return spanning two windows can be lost if you only combine their summary flags.

Python evaluates each signed rule over all positions in parallel using bit masks. For each position it groups paths by previously seen verdicts and whether a return or an evidence-only step has occurred. Those paths have the same possible future behavior for these questions. It keeps their exact total and first example. The Node.js peer counts completions backwards. The [study](../experiments/changes/RESULTS.md) compares both the ordered and all-orders answers with exhaustive replay. The [model audit](../experiments/changes/READINGS.md) examines mistakes hidden by a correct ending.

For separate histories, use [transition](reruns.md) to explain different inputs. For offline reviewers handling successive approved policies and current access checks, use the [review ledger](catchup.md).
