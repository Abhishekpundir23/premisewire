# Why did QA see a failure that the release desk missed?

Both desks have the same records. Both say the build is ready. QA published a failed test and withdrew it in the following save. The release desk published the two changes together. Only the QA desk showed a failing verdict.

A [brief](journal-brief.md) checks an account of one interval. A comparison replays two complete [journals](journal.md) from empty under one policy. It identifies differences in the records, the way they were published, the active evidence and the verdicts. It never merges or updates the histories.

## Try it with two SQLite desks

From the repository root with PremiseWire installed, create a temporary example. The setup writes the two fixture databases and a separate host context for Node. All subsequent comparisons are read-only.

```sh
d=$(mktemp -d)
python3 - "$d" <<'PY'
from dataclasses import asdict
from pathlib import Path
import sys

from experiments.journal_comparison.cases import cases
from premisewire import JournalStore, canonical

root = Path(sys.argv[1])
case = next(c for c in cases() if c.name == "visible_recovery")
(root / "checkout.pw").write_text(case.left_source, encoding="utf-8")
host = {"policy": asdict(case.policy), "goal": case.goal}
for desk in (case.left, case.right):
    name = desk.receiver
    db = JournalStore(root / f"{name}.db", case.policy, name)
    db.apply(desk.update(), target=desk.pin)
    (root / f"{name}.pin").write_text(desk.pin)
    host[name] = {"target": desk.pin, "update": desk.update().hex()}
(root / "host.json").write_text(canonical(host))
PY
```

In that shell, send the comparison bytes to a file. The second command checks the file independently before printing any findings.

```sh
premisewire journal compare qa "$d/checkout.pw" "$d/qa.db" release "$d/release.db" \
  release.ready --left-target "$(cat "$d/qa.pin")" --right-target "$(cat "$d/release.pin")" \
  > "$d/comparison.json"
premisewire journal verify-comparison qa "$d/checkout.pw" "$d/qa.db" release "$d/release.db" \
  release.ready "$d/comparison.json" --left-target "$(cat "$d/qa.pin")" \
  --right-target "$(cat "$d/release.pin")" --text
```

Look for QA save 2, which introduced `runner:2` and `runner:3`. The right desk has no matching second verdict change. The first group after which the two histories looked different is save 2 in this example. In general, save positions and change numbers differ.

Both commands return exact JSON bytes by default, without a newline. Use `--text` on either command for a local explanation. For a pipe, put `-` in the packet position and read the policy from a file. A rejected input exits with status 2 and withholds the report. The source provides the common policy. Each database supplies its own records.

## Independent Node.js verification

Use the host's context from setup and the received comparison file. Keep them separate in an application. The recipient needs its own trusted histories and pins for both desks.

```sh
node --input-type=module - "$d" <<'JS'
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { verifyComparison } from './integrations/node/journal-comparison.mjs';
const read = name => readFileSync(process.argv[2] + '/' + name);
const host = JSON.parse(read('host.json'));
function local(receiver) {
  const { update, target } = host[receiver];
  return new Journal({ policy: host.policy, receiver })
    .apply(Buffer.from(update, 'hex'), { target });
}
const pins = { left_target: host.qa.target, right_target: host.release.target };
const report = verifyComparison(read('comparison.json'), local('qa'),
  local('release'), host.goal, pins);
console.log(report.verdict.result, report.verdict.first.left.at,
            report.left.receipt === report.right.receipt);
JS
```

Expect `different 2 true`. To originate the same report in JavaScript use `compareJournals(left, right, goal, pins)` and the canonical encoder `encodeChallenge` in `integrations/node/challenge.mjs`.

## Python API

```python
from experiments.journal_comparison.cases import cases
from premisewire import canonical, compare_journals, render_comparison, verify_comparison

c = next(c for c in cases() if c.name == "visible_recovery")
pins = dict(left_target=c.left.pin, right_target=c.right.pin)
report = compare_journals(c.left, c.right, c.goal, **pins)
packet = canonical(report).encode()
checked = verify_comparison(packet, c.left, c.right, c.goal, **pins)
assert checked["verdict"]["first"]["right"] is None
print(render_comparison(packet, c.left, c.right, c.goal, **pins))
```

## What the comparison means

The format is `premisewire/journal-comparison/1`. Verification requires the exact canonical UTF-8 bytes, at most 1 MiB. Both readers recompute from the ordered pair of host-selected journals and the expected unsigned goal. Reversing the desks changes the question. Each desk entry gives its receiver, target pin, counts, gap positions, closing verdict and digest of the closing receipt.

| Field | What it compares | How to investigate |
| --- | --- | --- |
| `records` | All events across all writers, including unrelated traffic. | Check the first ID found only on the left, only on the right, or with different contents under the same ID. A fork also changes later predecessor hashes. Counts include these differing records. IDs here follow writer name then numeric sequence. |
| `publication` | The first mismatched save by ordinal, group kind and ordered IDs. | Read both groups. Identical groups can still contain different versions of an event. Missing groups appear as null. |
| `evidence` | The sequence of changes in active facts relevant to this goal, including opposing rules and paths that did not fire. | Compare assertion IDs, claim values and evidence text. Withdrawal IDs appear for inspection. Withdrawing the same assertion under different IDs has the same effect on active facts. |
| `verdict` | The sequence of verdict changes, starting from the empty policy state. | Look at the first different verdict or the first change present on only one desk. A replacement approval can change evidence without changing a verdict. |

A save exposes its endpoint. Assertion and withdrawal within the same save cancel. Each sequence skips saves that did not change that particular result. The `first.index` is the one-based change number on that sequence. Each witness gives a local one-based save position, group kind, verdicts before and after, net added IDs and withdrawn IDs with their withdrawal records. If one sequence ends earlier, its witness is null. If the observed sequences agree, `first` is null. This is the earliest visible difference in those sequences. It cannot establish simultaneous events, blame or a unique cause.

For each sequence a different closing value establishes `different`. Otherwise, **any gap on either side yields `uncertain`**, even if apparently unrelated. An observable difference may still be shown, since the missing saves might change how the sequences line up. For a separate check of which gaps could change the answer, use [gap analysis](journal-gaps.md). It retains this comparison in full. With complete histories, the result is `same` or `different` according to the whole sequence.

## Limits

The desks need a shared policy and a meaningful common starting point. The caller chooses the two historical pins independently. Reading two databases does not create a simultaneous snapshot. Verify the desks, their access rights, the scope of the review and freshness before relying on any comparison. A hidden outage that the collector recorded as an ordinary save will not be discovered here. The report omits evidence strings but reveals identifiers, judgments, counts and digests. It cannot decide which copy is authoritative or grant approval.

The [optional A2A example](../integrations/a2a/COMPARISON.md) checks the same bytes inside a completed task. That example caps the entire response at 4,096 bytes, so some valid comparison packets will not fit.

For measured results and failures of simpler comparisons, see the [paired review study](../experiments/journal_comparison/RESULTS.md).
