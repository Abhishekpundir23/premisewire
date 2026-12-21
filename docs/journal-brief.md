# Did checkout pass the whole time?

The test was passing when you left and passing when you returned. Another agent says it stayed green. A decision brief lets your desk check what the other agent saw, down to the saved failure and its withdrawal. Both desks need the same [receiver journal](journal.md) and independently trusted opening and closing pins.

## Try a recovered build

From a checkout with PremiseWire installed, create a temporary SQLite desk from one of the synthetic [release histories](../experiments/journal_brief/cases.py). This is the only step that writes to the database. The example also saves a separate copy of the trusted context for a Node.js reader.

```sh
d=$(mktemp -d)
python3 - "$d" <<'PY'
import sys
from dataclasses import asdict
from pathlib import Path
from experiments.journal_brief.cases import cases
from premisewire import JournalStore, canonical

root = Path(sys.argv[1])
c = next(x for x in cases() if x.name == "checkout_returned")
end = c.end
(root / "review.pw").write_text(c.source, encoding="utf-8")
(root / "since").write_text(c.opening.pin)
(root / "target").write_text(end.pin)
JournalStore(root / "desk.db", c.policy, end.receiver).apply(end.update(), target=end.pin)
context = dict(policy=asdict(c.policy), journal=end.update().hex(),
               since=c.opening.pin, target=end.pin)
(root / "context.json").write_text(canonical(context))
PY
```

Run both readers in that same shell. Redirect the bytes directly. A trailing newline changes the message.

```sh
premisewire journal brief checkout "$d/review.pw" "$d/desk.db" release.ready \
  --since "$(cat "$d/since")" --target "$(cat "$d/target")" > "$d/brief.json"
premisewire journal verify-brief checkout "$d/review.pw" "$d/desk.db" release.ready \
  "$d/brief.json" --since "$(cat "$d/since")" --target "$(cat "$d/target")" --text
```

Save 2 moved the verdict from supported to refuted. Save 3 restored support. The output names both records added at save 2 and the two withdrawals at save 3. Omit `--text` to get the checked JSON. For a pipe, replace the packet filename with `-` and keep the source in a file. On verification failure the CLI exits with status 2 and withholds the report.

## Check the Python message in Node.js

The host provides the receiver, goal, policy, journal and pins. In this local exercise both programs use files from the same fixture. In a service, keep the host context separate from anything the sender can supply.

```sh
node --input-type=module - "$d" <<'JS'
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { verifyBrief } from './integrations/node/journal-brief.mjs';
const read = name => readFileSync(process.argv[2] + '/' + name);
const { policy, journal, since, target } = JSON.parse(read('context.json'));
const end = new Journal({ policy, receiver: 'checkout' })
  .apply(Buffer.from(journal, 'hex'), { target });
const result = verifyBrief(read('brief.json'), end, 'release.ready', { since, target });
console.log(result.outcome, result.first_verdict, result.last_verdict);
JS
```

Expect `returned 2 3`. A Node.js sender can call `decisionBrief(end, goal, { since, target })` from the same module. A Python application can use the three functions below with a checked journal and an unsigned goal name.

```python
from experiments.journal_brief.cases import cases
from premisewire import decision_brief, render_brief, verify_brief

case = next(c for c in cases() if c.name == "checkout_returned")
pins = dict(since=case.opening.pin, target=case.end.pin)
data = decision_brief(case.end, case.goal, **pins)
result = verify_brief(data, case.end, case.goal, **pins)
assert result["outcome"] == "returned"
print(render_brief(data, case.end, case.goal, **pins))
```

## Reading a brief

The format is `premisewire/journal-brief/1`, canonical UTF-8 JSON up to 1 MiB. Both readers replay the [watch](watch.md), rebuild the message and require byte equality. The returned object comes from that local replay. The `receipt` field is the SHA-256 digest of the canonical closing receipt. Pins bind the history, including its policy, receiver and grouping.

| Outcome | Meaning, in order of precedence |
| --- | --- |
| `changed` | The closing verdict differs from the opening one. |
| `returned` | The verdict visibly changed and came back. |
| `uncertain` | The endpoints agree and at least one gap could hide a change. |
| `evidence` | Only the active evidence changed. |
| `steady` | No changes to the verdict or its active evidence were recorded. |

Step 1 is the first publication after the opening. A single commit exposes only its closing verdict. A gap exposes its endpoint and leaves intermediate saves unknown. Always read `gaps`, even for a known change or recovery. The list gives every gap position. The `findings` preserve the watch's answers including unknowns.

`first` points to the earliest visible change in evidence or verdict. `first_verdict` and `last_verdict` locate the first and last observed changes in verdict. Missing positions are null. `changes` describes those distinct positions in order, at most three. Use a full watch for intervening changes.

Each selected position cites added assertion IDs and withdrawn IDs paired with their withdrawal records. These are net changes across relevant rule inputs, including both signs and inactive paths. An assertion added and withdrawn within one save cancels out. The citations do not prove which single record caused a change.

## Where it fits

The packet omits evidence text. IDs, outcomes, goals and pins can still reveal sensitive information. Check access before sharing. The brief cannot authenticate its sender, detect an unreported outage, supply missing history or authorize a release. Check freshness and policy again at the point of action.

A trusted local template matched all 24 [scripted histories](../experiments/journal_brief/RESULTS.md). Use it when one application owns the whole review. The brief costs extra bytes and replay work. Its use is letting an independent reader reject a changed account of the same history.
