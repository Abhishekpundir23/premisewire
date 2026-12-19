# Replay commit visibility in Node.js

Use Node.js 22+ to check which decisions a receiver made available between two snapshots. An atomic update can add a conflicting assertion and withdraw it before the next reader sees the data. A [visibility report](../../docs/visibility.md) separates that possibility from a recorded conflict.

## Try the meeting example

Run from the checkout with Python 3.11–3.14 and Node.js 22+. Python prepares the trusted fixtures and produces the reports. The Node.js reader checks each report independently and needs no Python runtime once it has the host inputs.

```sh
export PYTHONPATH=src
node --input-type=module <<'JS'
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { verifyVisibility } from './integrations/node/visibility.mjs';

const python = (...args) => execFileSync('python3', args);
const host = JSON.parse(python('-c', `
from dataclasses import asdict
from pathlib import Path
from premisewire import canonical, cursor, digest, packet, parse

directory = Path('examples/visibility')
before = parse((directory/'before.pw').read_text())
after = parse((directory/'after.pw').read_text())
print(canonical(dict(
    policy=asdict(after[0]), events=packet(*after)['events'],
    opening=cursor(*before), before_snapshot=digest(*before),
    after_snapshot=digest(*after), goal='meeting.ready',
)))
`));
const dir = 'examples/visibility/';
for (const name of ['separate', 'together', 'gap']) {
  const path = dir + name + '.json';
  const boundaries = JSON.parse(readFileSync(path, 'utf8'));
  const wire = python('-m', 'premisewire', 'visibility', dir + 'before.pw',
    dir + 'after.pw', host.goal, path);
  const checked = verifyVisibility(wire, { ...host, boundaries });
  console.log(name, checked.findings.conflict);
}
JS
```

Expect `separate yes`, `together no` and `gap unknown`. Only the first history records a conflicting decision. The last two both list `conflict` in the hypothetical `interior` for one-at-a-time delivery. No report establishes that a person or agent actually read a decision.

## Host contract

- Use the [change reader’s trusted inputs](changes.md#trust-and-bounds) with `boundaries` in place of `order`. Supply a validated policy, full event log, opening cursor, both pinned snapshot digests and goal. Keep the evidence text local to authorized receivers. Reports disclose writer IDs and update groups.
- Get boundaries independently from the receiver’s transaction log. Each group has exactly `kind` (`commit` or `gap`) and a nonempty `events` array. Include each new ID once and preserve each writer’s sequence. Independent writers can appear in either order within a group. Supply `[]` for an empty interval.
- `traceVisibility(host)` produces a report. `verifyVisibility(wire, host)` returns a fresh replay or throws. Pass canonical UTF-8 JSON as a string or `Uint8Array` up to 1 MiB with at most one trailing LF. The reader checks writer chains and snapshot digests. The host authenticates writers, validates the history and establishes which boundaries are trustworthy.
- The full log can contain 2,048 events. Interior analysis allows 4,096 prefix positions per group including its endpoints and 8,192 interior positions overall. A skipped group has `interior: null` and consumes no budget. Recorded decisions still count.
