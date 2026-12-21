# Can the customer collect order 817?

The shop says the order is paid and on shelf B4. A counter scanner says someone collected it. The clerk finds that the receipt belonged to order 871. Cancel the pickup scan and the customer can collect the books. Cancel the shelf record instead and the evidence says they cannot.

Both corrections have exactly the same 38 bytes of save instructions. Both have valid evidence under their own histories. The desk needs a separately trusted **target pin** to know which correction the order service approved.

## Try it

Run from a checkout with the package installed. The demo uses a synthetic order and a fixed approval. No service or credentials are needed.

```sh
python3 -m examples.journal_prefix_demo
python3 -m examples.journal_prefix_demo --json > pickup.json
```

The [demo](../examples/journal_prefix_demo.py) accepts the receipt correction and refuses the other. It then loses a reply and repeats the approved exchange. An advanced copy at the counter would change which records the sender had to supply. The original counter snapshot lets the desk recover without adding another save.

## Python and SQLite

A prefix is a continuous history from one writer, starting at its first event. A second journal can supply prefixes even when its own saves group events differently. Only the receiving desk's publication history determines which answers it saw.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.journal_prefix_demo import SOURCE, TARGET
from premisewire import Journal, JournalStore, Watch, parse

policy, events = parse(SOURCE)
cuts = [dict(kind="commit", events=[e.id]) for e in events]
opening = Journal(policy, "order-817", events[:2], boundaries=cuts[:2])
counter = Journal(policy, "counter", events[1:3], boundaries=cuts[1:3])
closing = Journal(policy, "order-817", events, boundaries=cuts)

request = opening.inventory(counter)
frame, suffix = closing.supply(opening, request)
parts = dict(local=counter, suffix=suffix, target=TARGET)
saved = opening.apply_partial(frame, **parts)
assert saved.apply_partial(frame, **parts) is saved
_, report = Watch(opening, ["pickup"]).follow(saved, target=TARGET)
assert report["answers"]["pickup"]["findings"]["conflict"] == "yes"

with TemporaryDirectory() as tmp:
    db = Path(tmp) / "orders.db"
    desk = JournalStore(db, policy, "order-817")
    desk.apply(opening.update(), target=opening.pin)
    assert desk.apply_partial(frame, **parts).pin == TARGET
    reopened = JournalStore(db, policy, "order-817")
    with reopened.session(target=TARGET) as session:
        assert session.apply_partial(frame, **parts) is session.journal
```

The store checks the saved opening and writes the whole update in one transaction. A [retained session](journal-session.md) can reuse a checked head. The host is responsible for preserving the original counter snapshot and response if recovery after a restart matters.

## Node.js

From the same directory with Node.js 22 or newer, reconstruct the fixture from the demo and compare both messages. Hex here is just a convenient way to read the example. A live application must get the approved target from its own trusted source.

```sh
node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';

const data = JSON.parse(readFileSync('pickup.json', 'utf8'));
const policy = {
  name: 'bookstore',
  sources: { shop: ['paid'], desk: ['shelved', 'collected'] },
  rules: [
    { id: 'ready', head: 'pickup', body: ['paid', 'shelved'] },
    { id: 'taken', head: '!pickup', body: ['collected'] },
  ],
};
const bytes = hex => Buffer.from(hex, 'hex');
const restore = (receiver, hex, target) =>
  new Journal({ policy, receiver }).apply(bytes(hex), { target });
const opening = restore(data.receiver, data.opening, data.since);
const local = restore(data.local_receiver, data.local, data.local_pin);
const request = opening.inventory(local);
const target = data.target;
const frame = bytes(data.frame);
const suffix = bytes(data.cases.receipt.suffix);
const saved = opening.applyPartial(frame, { local, suffix, target });
assert.deepEqual(saved.supply(opening, request), { frame, suffix });
assert.equal(saved.applyPartial(frame, { local, suffix, target }), saved);
assert.throws(() => opening.applyPartial(frame, {
  local, suffix: bytes(data.cases.shelf.suffix), target,
}));
JS
```

## What crosses the link

1. Authorize both parties, the receiver, the policy and disclosure of writer progress. Confirm the sender has the exact opening pin in its history. A pin is a digest. It conveys no permission and cannot authenticate a sender.
2. The receiver sends canonical UTF-8 JSON containing just the advancing writer names with sequence numbers and tip digests, up to 8,192 bytes. The two journals must agree on all shared writer prefixes, including shorter ones.
3. The sender checks those tips and returns a PWC1 save frame and any missing PWB1 records. A zero-length suffix means no second message. The sender never needs the counter's publication schedule.
4. The receiver uses its original checked journals, validates supplied rows and the closing evidence digest, and checks the exact receiver target. A missing, surplus or altered record fails the update. On refusal, investigate the histories and approval before starting another exchange.
5. On a lost reply, retry with the same bytes, target and local snapshot. A different snapshot can work only if it describes the same compatible inventory. A stale response cannot move a newer receiver backward.

This is a library API. The [wire formats](journal.md) stay the same. Copying existing indexes and writer chains still takes work. New event validation skips replay of old events.

## When to choose it

Use inline delivery by default for small notes and compressible logs. Consider partial delivery when a compatible journal is already available, evidence is expensive to send and the request can travel with an existing message. The [paired measurements](../experiments/journal_prefix/RESULTS.md) include a retry, compression and constructing a journal just for the transfer. The [earlier comparison tool](journal-partial.md) estimates uncompressed bytes from your own journals. It cannot predict latency.
