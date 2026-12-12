# Node.js writer

A single JavaScript agent can publish observations to a Python replica. Node.js 22+ and its built-in modules are sufficient. The trusted host supplies the pinned `policy` ID, one declared `agent` and the **complete** `sources` mapping from the same Python policy. Include all agents, even if this process writes for only one. Binary frames use their sorted indexes. The writer pins a copy of the selected indexes and permissions at construction and cannot verify the mapping from the policy ID alone.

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

## Binary transfer

`ci.binary()` returns a Node `Buffer` containing one PWB1 frame. Pass an acknowledged cursor to `ci.binary(checkpoint)` to send just the suffix. Use a byte-preserving transport with a frame boundary. The example below uses the environment from above and sends one independent snapshot to a fresh receiver.

```sh
node --input-type=module <<'JS' | python3 -c '
import os, sys, premisewire as pw
policy, events = pw.parse(os.environ["WIRE_DOC"])
frame = sys.stdin.buffer.read()
events = pw.load_packet(policy, events, frame, writers={"ci"})
assert frame == pw.pack(policy, events)
print(pw.evaluate(policy, events, "tests.pass")["status"])
'
import { Writer } from './integrations/node/writer.mjs';
const ci = new Writer(JSON.parse(process.env.CONFIG));
ci.assert('tests.pass', 'Suite passed ✓');
process.stdout.write(ci.binary());
JS
```

## Ownership

Keep one active writer per source and policy. This in-memory producer starts at sequence one. Persist the full history and replay it in order before resuming a stream after a restart. Never restart the sequence under the same source and policy. The host must authenticate the sender and bind its identity to `writers` on receipt. Hashes alone cannot establish identity.

## Verify a GitHub checks comparison

A second agent can verify a `premisewire compare-github` report offline. Obtain the earlier and later fingerprints from **independently trusted** Python `capture-github` records. Reading the pins from the incoming comparison would let a sender choose its own evidence.

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyChange } from './integrations/node/verify-change.mjs';
const pin = file => JSON.parse(readFileSync(file, 'utf8')).fingerprint;
const change = verifyChange(
  readFileSync('change.json'), pin('trusted-before.json'), pin('trusted-after.json')
);
console.log(change.after.status, change.receipt_current, change.explanation);
JS
```

Pass the original compact UTF-8 JSON as bytes or text, with at most one final LF. The verifier throws on mismatched fingerprints, incompatible captures or any difference from the recomputed canonical report. It derives required-job verdicts and minimum explanations directly from pass, failure and unknown states. It compares the pinned receipts without recreating them. The host authenticates the captures and checks freshness. Even a verified result grants no release authority.
