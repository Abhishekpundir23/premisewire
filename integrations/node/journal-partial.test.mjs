import assert from 'node:assert/strict';
import { test } from 'node:test';
import { estimate, inventory, send, receive } from '../../experiments/journal_partial/peer.mjs';
import { Journal } from './journal.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'pickup',
  sources: { lab: ['sealed'], constructor: ['paid'], dock: ['blocked'] },
  rules: [
    { id: 'go', head: 'ready', body: ['paid', 'sealed'] },
    { id: 'stop', head: '!ready', body: ['blocked'] },
  ],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const json = obj => Buffer.from(JSON.stringify(obj));

function setup(paid = 'Invoice', first = 'Packed', second = 'Repacked') {
  const root = new Journal({ policy, receiver: 'dispatch' });
  const writer = agent => new Writer({ agent, policy: root.policyId, sources: policy.sources });
  const office = writer('constructor'), lab = writer('lab'), dock = writer('dock');
  const a = office.assert('paid', paid), b = lab.assert('sealed', first);
  const c = dock.assert('blocked', 'Wrong gate');
  const d = lab.retract(b, 'Torn wrapper'), e = lab.assert('sealed', second);
  const f = dock.retract(c, '別の入口 🚚');
  const events = [office, dock, lab].flatMap(w => w.packet().events);
  const save = (receiver, ...boundaries) => {
    const ids = new Set(boundaries.flatMap(group => group.events));
    return new Journal({ policy, receiver, boundaries,
      events: events.filter(row => ids.has(row.agent + ':' + row.seq)) });
  };
  const open = save(root.receiver, commit(a, b));
  const close = (...groups) => save(root.receiver, ...open.boundaries, ...groups);
  const local = save('lab', gap(b, d, e)); // Does not have the office or dock events.
  const partial = save('lab', gap(b, d), commit(c));
  const full = save('lab', commit(b, c, d, e, f), commit(a));
  return { root, open, local, partial, full, lab,
    separate: close(commit(c), commit(f), commit(d, e)),
    atomic: close(commit(c, f), commit(d, e)),
    unknown: close(gap(c, f), commit(d, e)) };
}

test('partial writer coverage preserves separate, atomic and unknown histories on retry', () => {
  const state = setup(), { open, local, partial, full, root, lab } = state;
  assert.deepEqual(inventory(open, local), json(lab.cursor()));
  for (const [name, conflict] of [['separate', 'yes'], ['atomic', 'no'], ['unknown', 'unknown']]) {
    const end = state[name], target = end.pin;
    const review = new Watch(open, ['ready']);
    const expected = review.advance(end.update({ since: open.pin }), { target });
    for (const source of [local, partial, full, root, open]) {
      const { frame, suffix } = send(open, end, inventory(open, source));
      assert.deepEqual(frame, end.update({ since: open.pin, cached: true }));
      assert.equal(suffix.length === 0, source === full);
      const result = receive(open, source, frame, suffix, target);
      assert.deepEqual(result.update(), end.update());
      const { report, watch } = review.follow(result, { target });
      assert.deepEqual(report, expected.report);
      assert.equal(report.answers.ready.findings.conflict, conflict);
      assert.deepEqual(watch.receipt('ready'), expected.watch.receipt('ready'));
      assert.equal(receive(result, source, frame, suffix, target), result);
    }
  }
});

test('inventory must advance only compatible prefixes, including shorter local histories', () => {
  const { root, open, local, separate, full, lab } = setup();
  const request = inventory(open, local);
  const bad = setup('Invoice', 'Packed', 'Other');
  const original = JSON.parse(inventory(root, open));
  for (const data of [
    inventory(open, bad.local), json(original), json({ lab: [4, lab.cursor().lab[1]] }),
    json({ missing: lab.cursor().lab }), json({ lab: [true, original.lab[1]] }),
    Buffer.concat([request, Buffer.from('\n')]), Buffer.alloc(8193), json([]), json(null),
    Buffer.from('{"lab":null,' + request.subarray(1).toString()),
    json({ lab: lab.cursor().lab, dock: JSON.parse(inventory(root, full)).dock }),
  ]) assert.throws(() => send(open, separate, data));
  assert.throws(() => inventory(separate, setup('Wrong invoice').open));
  assert.throws(() => inventory(open, setup('Invoice', 'Broken').local));
  assert.throws(() => send(open, full, request));
  const other = new Journal({ policy: { ...policy, name: 'other' }, receiver: 'dispatch' });
  assert.throws(() => inventory(open, other));
  assert.throws(() => send(root, other, Buffer.from('{}')));
  assert.throws(() => inventory(open, { policyId: open.policyId, events: [] }));
});

test('the bound charges for all writers, each known tip and exactly one inventory', () => {
  const { open, local, full, separate } = setup('Invoice', 'Packed', '🔧'.repeat(512));
  const request = inventory(open, local);
  // Dock is declared but present in neither the opening nor the lab cache.
  const omitted = 8 + Buffer.byteLength('Torn wrapper') + 2048;
  const minimum = omitted - request.length - (69 + 2 * 32 + 3 * 5);
  assert.deepEqual(estimate(open, local), { request, minimum });
  const inline = separate.update({ since: open.pin });
  for (const cache of [local, full]) {
    const bound = estimate(open, cache);
    const { frame, suffix } = send(open, separate, bound.request);
    const saved = inline.length - bound.request.length - frame.length - suffix.length;
    assert.ok(bound.minimum > 0 && bound.minimum <= saved);
    if (cache === local) assert.equal(bound.minimum, saved);
  }
});

test('unused, omitted, malformed and altered evidence fail on delivery and retry', () => {
  const { root, open, local, partial, full, separate, atomic } = setup();
  const target = separate.pin;
  const packet = x => send(open, separate, inventory(open, x));
  const { frame, suffix } = packet(local);
  assert.equal(suffix[68], 3); // Office, dock and lab including zero-row groups.
  const grouped = send(open, atomic, inventory(open, local)).frame;
  const complete = packet(full);
  const alternate = setup('Invoice', 'Packed', 'Changed').local;
  for (const journal of [open, separate]) {
    const attempt = (s, f = frame, l = local, t = target) =>
      receive(journal, l, f, s, t);
    assert.throws(() => attempt(suffix, grouped));
    assert.throws(() => attempt(suffix, frame.subarray(0, -1)));
    assert.throws(() => attempt(suffix, frame, alternate));
    assert.throws(() => attempt(suffix, frame, local, full.pin));
    assert.throws(() => attempt(suffix, complete.frame, full));
    assert.throws(() => attempt(suffix, frame, root));
    for (const invalid of [packet(partial).suffix, complete.suffix,
      suffix.subarray(0, -1), Buffer.concat([suffix, Buffer.from([0])])]) {
      assert.throws(() => attempt(invalid));
    }
    // Drop a zero-row writer and adjust the count. All supplied rows still agree.
    const absent = Buffer.from(suffix.subarray(0, -37));
    absent[68]--;
    assert.throws(() => attempt(absent));
    for (let i = 0; i < suffix.length; ++i) {
      const changed = Buffer.from(suffix);
      changed[i] ^= 1;
      assert.throws(() => attempt(changed), 'Changed packet byte ' + i);
    }
    assert.deepEqual(attempt(suffix).update(), separate.update());
  }
});

test('no-op and maximum writer count, including writer slot 31 and 2048 events', () => {
  const agents = Array.from({ length: 32 }, (_, i) => 'writer' + String(i).padStart(2, '0'));
  const sources = Object.fromEntries(agents.map(k => [k, ['x']]));
  const policy = { name: 'limit', sources, rules: [] };
  const root = new Journal({ policy, receiver: 'review' });
  const unchanged = send(root, root, inventory(root, root));
  assert.equal(unchanged.suffix.length, 0);
  assert.equal(receive(root, root, unchanged.frame, unchanged.suffix, root.pin), root);
  const events = [], ids = [];
  for (const agent of agents) {
    const w = new Writer({ policy: root.policyId, agent, sources });
    for (let i = 0; i < 64; i++) ids.push(w.assert(i % 2 ? '!x' : 'x', 'Check ' + i));
    events.push(...w.packet().events);
  }
  const local = new Journal({ policy, receiver: 'remote', events: events.slice(0, -1),
    boundaries: [commit(...ids.slice(0, -1))] });
  const end = new Journal({ policy, receiver: 'review', events, boundaries: [gap(...ids)] });
  const { frame, suffix } = send(root, end, inventory(root, local));
  assert.equal(suffix[68], 32);
  assert.equal(frame.at(-1), 0xdf);
  assert.deepEqual(receive(root, local, frame, suffix, end.pin).update(), end.update());
});
