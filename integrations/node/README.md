# Node.js writer

A single JavaScript agent can publish observations to a Python replica. Node.js 22+ and the built-in crypto module are sufficient. The trusted host configures the pinned `policy` ID, a declared `agent` and its permitted `sources` mapping. The writer cannot infer permissions from a digest, so derive both from the same trusted Python policy.

Run this from the repository root. It sends an initial claim, withdraws it, and sends only the correction and replacement in the second packet.

```sh
export PYTHONPATH=src
export WIRE_DOC="$(printf 'wire 1 check\nsource ci tests.pass\n')"
export CONFIG="$(python3 -c '
import json, os, premisewire as pw
policy, _ = pw.parse(os.environ["WIRE_DOC"])
print(json.dumps(dict(policy=pw.policy_id(policy), agent="ci", sources=policy.sources)))
')"
node --input-type=module <<'JS' | python3 -c '
import os, sys, premisewire as pw
policy, events = pw.parse(os.environ["WIRE_DOC"])
for line in sys.stdin:
    events = pw.load_packet(policy, events, line, writers={"ci"})
    print(pw.evaluate(policy, events, "tests.pass")["status"])
'
import { Writer } from './integrations/node/writer.mjs';
const ci = new Writer(JSON.parse(process.env.CONFIG));
const first = ci.assert('tests.pass', 'Suite passed');
console.log(JSON.stringify(ci.packet()));
const checkpoint = ci.cursor();
ci.retract(first, 'Stale build');
ci.assert('!tests.pass', 'Current build failed');
console.log(JSON.stringify(ci.packet(checkpoint)));
JS
```

The receiver prints `supported`, then `refuted`. In production use a checkpoint acknowledged by the receiver, limited to this source. The sender digest covers only this writer's history. A merged replica that includes other sources has its own digest.

Keep one active writer per source and policy. This in-memory producer starts at sequence one. Persist the full history and replay it in order before resuming a stream after a restart. Never restart the sequence under the same source and policy. The host must authenticate the sender and bind its identity to `writers` on receipt. Hashes alone cannot establish identity.
