# Verify a receiving agent's journal in Node.js

A release reviewer has already checked the first result. A failure and a withdrawal follow. Did another service publish a conflict between those two updates? Check an incremental [journal](../../docs/journal.md) against that service's independently trusted publication pin.

## A complete exchange

Run from the repository root with Node.js 22+. This example uses an in-memory reviewer and requires no packages. Both agents use the same validated policy. In an application, obtain the target pin from the trusted receiver through a separate authenticated channel.

```sh
node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import { Journal } from './integrations/node/journal.mjs';
import { Writer } from './integrations/node/writer.mjs';

const policy = { name: 'build', sources: { qa: ['tests.pass'] }, rules: [] };
const host = { policy, receiver: 'release' };
const root = new Journal(host);
const qa = new Writer({ agent: 'qa', policy: root.policyId, sources: policy.sources });
const commit = (...events) => ({ kind: 'commit', events });
const first = commit(qa.assert('tests.pass', 'Initial run passed'));
const saved = new Journal({ ...host, events: qa.packet().events, boundaries: [first] });
const failed = qa.assert('!tests.pass', 'Device failed');
const corrected = qa.retract(failed, 'Wrong build');
const events = qa.packet().events;
const publisher = new Journal({ ...host, events, boundaries: [
  first, commit(failed), commit(corrected),
] });

const since = saved.pin;
const target = publisher.pin;
const update = publisher.update({ since });
const reviewed = saved.apply(update, { target });
assert.equal(reviewed.apply(update, { target }), reviewed);
console.log('Conflict', reviewed.visibility('tests.pass', { since }).findings.conflict);

const small = publisher.update({ since, cached: true });
assert.equal(saved.apply(small, { target, cache: events }).pin, reviewed.pin);
console.log('Cached bytes', small.length);

const other = new Journal({ ...host, events, boundaries: [first, commit(failed, corrected)] });
assert.equal(other.snapshot, reviewed.snapshot);
assert.notEqual(other.pin, reviewed.pin);
assert.throws(() => saved.apply(other.update({ since }), { target }));
console.log('Grouped conflict', other.visibility('tests.pass', { since }).findings.conflict);
JS
```

Expect `Conflict yes`, `Cached bytes 38` and `Grouped conflict no`. The same final events can support different publication histories. Only the first matches the trusted pin.

## Reuse a checked event cache

If a second reader already holds the exact closing events, pass its local `Journal` directly as the PWC1 cache. In the example above, `other` contains the same evidence but saved the failure and correction together. Continue with those variables.

```js
const checked = saved.apply(small, { target, cache: other });
assert.equal(checked.visibility('tests.pass', { since }).findings.conflict, 'yes');
assert.equal(checked.apply(small, { target, cache: other }), checked);
```

The frame supplies the save boundaries and the independently trusted target verifies them. The cache can belong to another receiver. Its save boundaries, gaps and ordering across writers have no effect. It must use the same canonical policy, including for an empty transfer. Every writer must have exactly the expected events through the closing position. A cache one event ahead or behind fails. [Watch.advance](watch.md) accepts the same option.

Pass a `Journal` from this module in this process. For incoming JSON use the original array option and supply the full closing events. The checked path compares the saved writer tips and indexes only new rows. An exact retry checks the closing snapshot and canonical bytes. Creating or restoring the cache still requires validating its history. Appending still copies local state, so larger histories can take longer.

## Receiver contract

Pass options together, for example `journal.update({ since: saved.pin, cached: true })`. Calling `journal.update()` sends every event and its evidence. Passing a pin alone or misspelling the cache flag raises an error.

- Supply a validated policy shaped like Python's `asdict(policy)`, a stable receiver name and a complete event array such as `packet(policy, events)["events"]`. Empty journals need just the policy and receiver. The host authenticates the source, authorizes its writers and checks the freshness of the target. A pin alone cannot establish identity, authorization or freshness.
- A journal starts at the empty history. Its boundaries cover every event exactly once. Each group has `kind` equal to `commit` or `gap` and a nonempty `events` array of IDs. A gap marks unknown grouping. Writer sequences must stay in order. The journal sorts independent writers within a group and freezes its exposed records.
- Use `pin` for the journal's current position. Its `pins` array contains the empty pin followed by one per group. The ordinary event `snapshot` leaves out the receiver name and publication boundaries. Both `update` and `visibility` accept an optional `since` journal pin and start at the empty pin by default. No pin exists inside a group.
- `update` emits a `Buffer`. A PWJ1 update includes new evidence. PWC1 uses the reviewer's exact closing event cache, including the old prefix. It sends 36 header bytes plus one byte per new event. This still discloses writer indexes, group endings and gaps. Cache acquisition and transmission of the trusted target are separate costs.
- `apply` accepts a `Buffer` or `Uint8Array` up to 8 MiB. Supply `cache` only for PWC1. The full history fits 2,048 events. A failed check throws and leaves the old journal unchanged. Save the returned journal before acknowledging delivery. A repeat for the current target must match the exact canonical bytes from the offered opening, with a matching cache if applicable.
- Updates copy prior state and append new events without rehashing old evidence. With an array cache the reader also compares every saved prefix row. A [visibility query](visibility.md) validates the full event history again before producing a report. To resume after a process restart, restore the trusted policy, receiver, events and boundaries, then compare the rebuilt pin against the independently saved pin. The Python reviewer also offers a transactional SQLite store.
