import assert from 'node:assert/strict';
import { test } from 'node:test';
import { inventory, send, receive } from '../../experiments/journal_partial/peer.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'delivery',
  sources: { constructor: ['paid'], desk: ['sealed'], dock: ['blocked'] },
  rules: [
    { id: 'ok', head: 'release', body: ['paid', 'sealed'] },
    { id: 'hold', head: '!release', body: ['blocked'] },
  ],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const receiver = 'reception';

function fixture({ paid = 'Paid', retractFirst = false } = {}) {
  const root = new Journal({ policy, receiver });
  const writer = agent => new Writer({ agent, policy: root.policyId, sources: policy.sources });
  const bill = writer('constructor'), desk = writer('desk'), dock = writer('dock');
  const a = bill.assert('paid', paid), b = bill.assert('paid', 'Printed receipt');
  const c = desk.assert('sealed', 'Packed'), d = dock.assert('blocked', 'Hold');
  const e = dock.retract(d, '\ufeffBarrier lifted 🚚');
  const f = bill.retract(retractFirst ? a : b, 'Duplicate');
  const events = [desk, dock, bill].flatMap(w => w.packet().events);
  const build = (name, ...boundaries) => {
    const ids = new Set(boundaries.flatMap(row => row.events));
    return new Journal({ policy, receiver: name, boundaries,
      events: events.filter(row => ids.has(row.agent + ':' + row.seq)) });
  };
  const first = commit(a, b, c);
  const open = build(receiver, first);
  return {
    root, open,
    separate: build(receiver, first, commit(d), commit(e, f)),
    atomic: build(receiver, first, commit(d, e, f)),
    unknown: build(receiver, first, gap(d, e, f)),
    start: build('cache', commit(a)),
    partial: build('cache', commit(a, b, d)), // No desk record and one missing row per other writer.
    local: build('cache', gap(a, b, f)),
    enough: build('cache', commit(a, b, f, d, e)),
    all: build('cache', commit(a, b, c, d, e, f)),
  };
}

test('checked prefixes reproduce the reference bytes and decisions across save orders', () => {
  const set = fixture();
  for (const [key, conflict] of [['separate', 'yes'], ['atomic', 'no'], ['unknown', 'unknown']]) {
    const end = set[key], target = end.pin;
    for (const base of [set.root, set.open, end]) {
      for (const local of [set.root, set.start, set.partial, set.local, set.enough, set.all]) {
        const request = base.inventory(local);
        assert.deepEqual(request, inventory(base, local));
        const { frame, suffix } = end.supply(base, request);
        assert.deepEqual({ frame, suffix }, send(base, end, request));
        const expected = receive(base, local, frame, suffix, target);
        const saved = base.applyPartial(frame, { local, suffix, target });
        assert.deepEqual(saved.update(), expected.update());
        assert.equal(saved.visibility('release', { since: set.open.pin }).findings.conflict, conflict);
        assert.equal(saved.applyPartial(frame, { local, suffix, target }), saved);
      }
    }
  }
});

test('the inventory checks stale and competing tips before sending any evidence', () => {
  const { root, open, partial, separate, all } = fixture();
  const { start, partial: fork } = fixture({ paid: 'Other invoice' });
  assert.throws(() => open.inventory(start)); // Different shorter local prefix.
  assert.throws(() => open.inventory(fork));
  const req = open.inventory(partial);
  const tip = JSON.parse(req).dock;
  const json = obj => Buffer.from(JSON.stringify(obj));
  for (const bad of [open.inventory(fixture({ retractFirst: true }).all), root.inventory(open),
    Buffer.concat([req, Buffer.from(' ')]), Buffer.from('{"dock":0,' + req.subarray(1)),
    Buffer.alloc(8193), json({ unknown: tip }), json({ dock: [true, tip[1]] }),
    json({ dock: [2, tip[1]] }), json({ dock: [3, tip[1]] }), json([]), json(null)]) {
    assert.throws(() => separate.supply(open, bad));
    assert.throws(() => send(open, separate, bad));
  }
  assert.throws(() => separate.supply(all, Buffer.from('{}')));
  assert.throws(() => root.inventory(open, null));
  assert.throws(() => separate.supply(open, req, null));
});

test('changed local copy, alternate withdrawal, stale opening or wrong target fail closed', () => {
  const { open, local, separate: end, root, partial, all, atomic } = fixture();
  const competing = fixture({ retractFirst: true });
  const { frame, suffix } = end.supply(open, open.inventory(local));
  const other = competing.separate.supply(open, open.inventory(partial));
  for (const state of [open, end]) {
    const before = state.update();
    for (const alternative of [root, all, partial, competing.local]) {
      assert.throws(() => state.applyPartial(frame, { local: alternative, suffix, target: end.pin }));
      assert.throws(() => receive(state, alternative, frame, suffix, end.pin));
    }
    assert.throws(() => state.applyPartial(frame, { local: partial, suffix: other.suffix, target: end.pin }));
    assert.throws(() => state.applyPartial(frame, { local, suffix, target: atomic.pin }));
    assert.throws(() => state.applyPartial(frame, { local, suffix, target: all.pin }));
    assert.deepEqual(state.update(), before);
  }
  assert.throws(() => root.applyPartial(frame, { local, suffix, target: end.pin }));
  assert.throws(() => open.applyPartial(frame, { local: { ...local }, suffix, target: end.pin }));
  assert.throws(() => open.applyPartial(frame, { local: new Proxy(local, {}), suffix, target: end.pin }));
  assert.throws(() => open.applyPartial(frame, { local, suffix, target: end.pin, cache: local }));
  assert.throws(() => open.applyPartial(frame, { local, suffix: null, target: end.pin }));
  assert.throws(() => open.applyPartial(frame, { local, suffix, get target() { return end.pin; } }));
  const different = new Journal({ policy: { ...policy, name: 'other' }, receiver });
  assert.throws(() => open.applyPartial(frame, { local: different, suffix, target: end.pin }));
});

test('check every frame and packet byte on receipt and after a lost acknowledgment', () => {
  const { open, partial: local, separate: end } = fixture();
  const target = end.pin;
  const { frame, suffix } = end.supply(open, open.inventory(local));
  // Remove the zero-row desk group while retaining all the evidence rows.
  const desk = 69 + 37 + 4 + Buffer.byteLength('Duplicate');
  assert.equal(suffix[desk], 1);
  const dropped = Buffer.concat([suffix.subarray(0, desk), suffix.subarray(desk + 37)]);
  dropped[68]--;
  for (const state of [open, end]) {
    const attempt = (f, s) => state.applyPartial(f, { local, suffix: s, target });
    assert.throws(() => attempt(frame, dropped));
    for (const part of [frame, suffix]) {
      const invalid = bad => part === frame ? attempt(bad, suffix) : attempt(frame, bad);
      for (let i = 0; i < part.length; i++) {
        const changed = Buffer.from(part);
        changed[i] ^= 1;
        assert.throws(() => invalid(changed));
        assert.throws(() => invalid(part.subarray(0, i)));
      }
      assert.throws(() => invalid(Buffer.concat([part, Buffer.alloc(1)])));
    }
    const ok = attempt(new Uint8Array(frame), new Uint8Array(suffix));
    assert.deepEqual(ok.update(), end.update());
  }
});

test('at the journal limit, a new event enters the reviewer once and no old assertion is replayed', t => {
  const root = new Journal({ policy, receiver });
  const writer = new Writer({ agent: 'constructor', policy: root.policyId, sources: policy.sources });
  const ids = Array.from({ length: 2047 }, () => writer.assert('paid', 'Record'));
  const prior = writer.packet().events;
  const open = new Journal({ policy, receiver, events: prior, boundaries: [commit(...ids)] });
  const local = new Journal({ policy, receiver: 'archive', events: prior, boundaries: [gap(...ids)] });
  const last = writer.retract(ids[0], 'Refunded');
  const end = new Journal({ policy, receiver, events: writer.packet().events,
    boundaries: [commit(...ids), commit(last)] });
  const assertions = t.mock.method(Writer.prototype, 'assert');
  const withdrawals = t.mock.method(Writer.prototype, 'retract');
  const { frame, suffix } = end.supply(open, open.inventory(local));
  const saved = open.applyPartial(frame, { local, suffix, target: end.pin });
  assert.equal(saved.applyPartial(frame, { local, suffix, target: end.pin }), saved);
  assert.equal(assertions.mock.callCount(), 0);
  assert.equal(withdrawals.mock.callCount(), 1);
  assert.deepEqual(saved.update(), end.update());
});
