# Can a missing save hide a lapse in test coverage?

A release desk replaces a passing run and withdraws the old result in one save. QA receives the same records but loses the save boundaries between two snapshots. Both desks finish with a passing run. Was there ever a point at which QA had no passing test?

Run two versions of the incident from the checkout with PremiseWire installed.

```sh
python3 -m examples.journal_gaps_demo
```

| Runner's order | What a separate save could expose | Verdict histories | Evidence histories |
| --- | --- | --- | --- |
| Record the replacement, then withdraw the old pass | Two passing runs at once | Same | Uncertain |
| Withdraw the old pass, then record the replacement | No passing run until the replacement | Uncertain | Uncertain |

In the first case QA always has at least one passing run after its first approval. The second case needs the original save boundaries to resolve. In both cases the [recorded comparison](journal-comparison.md) remains uncertain about both histories.

## Check two SQLite journals

The setup writes two sample databases, the pins a host would retain independently and a local copy of the histories for Node.js. Use a fresh directory.

```sh
d=$(mktemp -d)
python3 - "$d" <<'PY'
from dataclasses import asdict
from pathlib import Path
import sys

from examples.journal_gaps_demo import POLICY, replacement
from premisewire import JournalStore, canonical

root = Path(sys.argv[1])
policy, left, right = replacement()
(root / "checkout.pw").write_text(POLICY, encoding="utf-8")
host = {"policy": asdict(policy)}
for desk in (left, right):
    name = desk.receiver
    db = JournalStore(root / f"{name}.db", policy, name)
    db.apply(desk.update(), target=desk.pin)
    (root / f"{name}.pin").write_text(desk.pin)
    host[name] = desk.update().hex()
(root / "host.json").write_text(canonical(host), encoding="utf-8")
PY
```

Both commands below open the databases read-only. The first writes a packet. The second verifies the packet against both histories before printing a local explanation.

```sh
premisewire journal analyze-gaps qa "$d/checkout.pw" "$d/qa.db" release "$d/release.db" \
  ready --left-target "$(cat "$d/qa.pin")" --right-target "$(cat "$d/release.pin")" \
  > "$d/analysis.json"
premisewire journal verify-gaps qa "$d/checkout.pw" "$d/qa.db" release "$d/release.db" \
  ready "$d/analysis.json" --left-target "$(cat "$d/qa.pin")" \
  --right-target "$(cat "$d/release.pin")" --text
```

Expect two possible QA schedules, one release schedule and one shared verdict history. Omit `--text` for exact canonical JSON bytes without a trailing newline. Either command accepts `--text`. Use `-` for the packet or policy on stdin. A rejected packet exits with status 2 and prints no report.

## Use the checked result in code

```python
from examples.journal_gaps_demo import replacement
from premisewire import analyze_gaps, canonical, verify_gap_analysis

_, qa, release = replacement()
pins = dict(left_target=qa.pin, right_target=release.pin)
packet = canonical(analyze_gaps(qa, release, "ready", **pins)).encode()
checked = verify_gap_analysis(packet, qa, release, "ready", **pins)
assert checked["observed"]["verdict"]["result"] == "uncertain"
assert checked["verdict"] == dict(result="same", left=1, right=1, shared=1)
assert checked["evidence"] == dict(result="uncertain", left=2, right=1, shared=1)
```

For text, `render_gap_analysis(packet, qa, release, "ready", **pins)` performs the same verification.

The [Node.js reader](../integrations/node/journal-gaps.mjs) can check the Python packet from the SQLite example. In a real handoff the host supplies its own trusted histories and pins. Only the analysis packet comes from the peer.

```sh
node --input-type=module - "$d" <<'JS'
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { verifyGapAnalysis } from './integrations/node/journal-gaps.mjs';
const read = name => readFileSync(process.argv[2] + '/' + name);
const host = JSON.parse(read('host.json'));
const pins = { left_target: String(read('qa.pin')), right_target: String(read('release.pin')) };
const local = (receiver, target) => new Journal({ policy: host.policy, receiver })
  .apply(Buffer.from(host[receiver], 'hex'), { target });
const qa = local('qa', pins.left_target), release = local('release', pins.right_target);
const checked = verifyGapAnalysis(read('analysis.json'), qa, release, 'ready', pins);
console.log(checked.verdict.result, checked.evidence.result);
JS
```

Expect `same uncertain`. To originate the report in JavaScript use `analyzeGaps(qa, release, 'ready', pins)`.

## Read a `premisewire/journal-gaps/1` report

* `observed` retains the complete original comparison, including its first recorded differences. No inferred saves enter either journal.
* `schedules` counts the ways each desk could have grouped relevant events. A known commit stays atomic. In a gap, each writer's events stay in sequence and can share a save. Different writers can interleave or publish together. Every assertion on a possible path to the goal counts, including opposing claims, inactive rules and later withdrawals. Other events cannot affect the goal. A gap containing only an unrelated heartbeat contributes one possibility. Counts multiply across gaps.
* `verdict` and `evidence` each count distinct sequences of changes on the left, right and in common (`shared`). Repeated values add no change. The two desks can have different unknown save boundaries even with identical input. A single common sequence that is the only possibility on both sides gives `same`. No common sequence gives `different`. Other overlaps remain `uncertain`. Counts give no probabilities.
* The `limit` is 256 schedules per desk. A larger count appears as `null`. If either side exceeds the limit, all six sequence counts are `null` and both results retain their recorded values.

Verification requires at most 1 MiB of exact UTF-8 bytes, a shared policy, the expected unsigned goal and both trusted pins in order. The pins cover separate snapshots. An unmarked outage or a missing event falls outside this analysis. A conclusion describes what a reviewer could have seen. It cannot establish what anyone read or authorize a release.

## Why it is safe to omit unrelated traffic

A projection removes every event that cannot affect the question, then drops the resulting empty saves. The remaining saves still respect each writer's order. In reverse, reinsert the removed events next to a retained event of their writer in the same gap, keeping their original order. A writer with no relevant events can share any save. A wholly unrelated gap can use a single save. These choices leave the decision and active evidence unchanged. This works because only the writer of an assertion can withdraw it and each desk has all records through the selected pin.

In Python each point on a grid records the number of events delivered by each relevant writer. A save can advance several writers at once. Every path ends at the same closing point, so the evaluator can reuse its answer when the next group begins. A gap with ten relevant events already admits at least 512 schedules, because even one fixed ordering has nine possible cuts. The reader can stop before building that grid. Node.js uses a separate insertion algorithm. The [exhaustive study](../experiments/journal_gaps/RESULTS.md) checks both against complete histories including unrelated events.
