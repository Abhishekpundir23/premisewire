# Replay a change report in Node.js

A Node.js 22+ receiver can check [goal changes](../../docs/changes.md) against its own copies of both snapshots. The reader evaluates signed rules at each position and counts possible completions backwards with `BigInt`. It chooses the first witness for each outcome by writer name. No Python runtime is needed once the host has the validated inputs.

## Try the meeting example

Run from the checkout with Python 3.11–3.14 and Node.js 22+. In this example Python projects the trusted fixture into a host object. A separate CLI invocation creates the report to check.

```sh
export PYTHONPATH=src
node --input-type=module <<'JS'
import { execFileSync } from 'node:child_process';
import { verifyChanges } from './integrations/node/changes.mjs';

const python = (...args) => execFileSync('python3', args);
const host = JSON.parse(python('-c', `
from dataclasses import asdict
from pathlib import Path
from premisewire import canonical, cursor, digest, packet, parse

directory = Path('examples/changes')
before = parse((directory/'before.pw').read_text())
after = parse((directory/'after.pw').read_text())
print(canonical(dict(
    policy=asdict(after[0]), events=packet(*after)['events'],
    opening=cursor(*before), before_snapshot=digest(*before),
    after_snapshot=digest(*after), goal='meeting.ready', order=None,
)))
`));
const wire = python('-m', 'premisewire', 'changes', 'examples/changes/before.pw',
  'examples/changes/after.pw', 'meeting.ready');
const checked = verifyChanges(wire, host);
console.log(checked.findings.conflict.count, 'of', checked.orders, 'orders include conflict');
JS
```

Expected output is `12 of 20 orders include conflict`. The count describes possible deliveries. It gives no estimate of how often a real agent encounters a conflict.

## Trust and bounds

- `traceChanges(host)` generates the report. `verifyChanges(wire, host)` returns a freshly computed report or throws on mismatch. It compares exact canonical UTF-8 JSON as a string or `Uint8Array` of at most 1 MiB, allowing one trailing LF.
- Supply a validated policy, full event log, opening cursor, both independently trusted snapshot digests, goal and order from the host. Keep this data local to the authorized receiver. The event log includes evidence text. The report omits that text but reveals writer IDs and possible sequences.
- The reader checks writer chains, opening prefixes and snapshot digests against those inputs. The host remains responsible for policy validation, author identity, access control, completeness and any claimed order. A report cannot supply its own trust anchors.
- Set `order` to `null` for all interleavings preserving each writer’s sequence. This mode accepts up to 64 new events and 4,096 prefix positions. To check one recorded order, pass the complete list of new event IDs in that order and produce the Python report with `--order`. The full history limit is 2,048 events. Neither file order nor a possible witness establishes the actual arrival sequence.
