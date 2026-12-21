import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Journal } from './journal.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'shipping',
  sources: { constructor: ['approved', 'packed'], lab: ['passed'], dock: ['blocked'] },
  rules: [
    { id: 'go', head: 'ready', body: ['approved', 'passed'] },
    { id: 'stop', head: '!ready', body: ['blocked'] },
  ],
};
const equivalent = {
  name: policy.name,
  sources: { dock: ['blocked'], lab: ['passed'], constructor: ['packed', 'approved'] },
  rules: [policy.rules[1], { ...policy.rules[0], body: ['passed', 'approved'] }],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });

function build({ approval = 'Signed', test = 'Pass', warning = 'Delay' } = {}) {
  const host = { policy, receiver: 'dispatch' };
  const root = new Journal(host);
  const writer = agent => new Writer({ agent, policy: root.policyId, sources: policy.sources });
  const owner = writer('constructor'), lab = writer('lab'), dock = writer('dock');
  const a = owner.assert('approved', approval), b = lab.assert('passed', test);
  const c = dock.assert('blocked', warning), d = owner.assert('packed', 'Crate 52');
  const e = dock.retract(c, 'Wrong pier');
  const events = [owner, lab, dock].flatMap(w => w.packet().events);
  const store = (options, boundaries) => {
    const ids = new Set(boundaries.flatMap(group => group.events));
    const rows = events.filter(row => ids.has(row.agent + ':' + row.seq));
    return new Journal({ ...options, events: rows, boundaries });
  };
  const open = store(host, [commit(a, b)]);
  const held = store(host, [commit(a, b), commit(c, d)]);
  const end = store(host, [commit(a, b), commit(c, d), commit(e)]);
  const cache = store({ policy: equivalent, receiver: 'archive' }, [gap(c, e), commit(b), commit(a, d)]);
  return { root, open, held, end, cache };
}

test('use only the cache events, preserving the verified receiver history and decision path', () => {
  const { open, end, cache } = build();
  assert.equal(cache.policyId, open.policyId);
  assert.equal(cache.snapshot, end.snapshot);
  assert.notEqual(cache.pin, end.pin);
  assert.notDeepEqual(cache.events, end.events);
  const before = cache.update();
  const since = open.pin, target = end.pin, data = end.update({ since, cached: true });
  const review = new Watch(open, ['ready']);
  const expected = review.advance(end.update({ since }), { target });
  for (const source of [cache, cache.events, end]) {
    const { watch, report } = review.advance(data, { target, cache: source });
    assert.deepEqual(report, expected.report);
    assert.equal(report.answers.ready.findings.conflict, 'yes');
    assert.deepEqual(watch.receipt('ready'), expected.watch.receipt('ready'));
    assert.deepEqual(watch.journal.pins, end.pins);
    assert.deepEqual(watch.journal.update(), end.update());
    const retry = watch.advance(data, { target, cache: source });
    assert.equal(retry.watch, watch);
    assert.equal(retry.report.events, 0);
  }
  assert.deepEqual(cache.update(), before);
  assert.throws(() => open.apply(data, { target: cache.pin, cache }));
  assert.throws(() => open.apply(end.update({ since }), { target, cache }));
});

test('reject old, new, absent and unused events even for retries and equal lengths', () => {
  const { open, held, end, cache } = build();
  const target = end.pin, data = end.update({ since: open.pin, cached: true });
  // Replace the entire lab history with an extra dock report, preserving total length.
  const dock = new Writer({ agent: 'dock', policy: open.policyId, sources: policy.sources });
  const stop = dock.assert('blocked', 'Delay');
  dock.retract(stop, 'Wrong pier');
  dock.assert('blocked', 'Extra delay');
  const extra = dock.packet().events.at(-1);
  const withoutLab = cache.events.filter(row => row.agent !== 'lab');
  const replace = new Journal({ policy, receiver: 'shelf', events: [...withoutLab, extra],
    boundaries: [commit('constructor:1', 'constructor:2', 'dock:1', 'dock:2', 'dock:3')] });
  const ahead = new Journal({ policy, receiver: 'shelf', events: [...cache.events, extra],
    boundaries: [...cache.boundaries, commit('dock:3')] });
  const wrong = [held, ahead, replace, build({ approval: 'Unsigned' }).cache,
    build({ test: 'Other bench' }).cache, build({ warning: 'Other delay' }).cache];
  for (const source of wrong) {
    for (const journal of [open, end]) {
      assert.throws(() => journal.apply(data, { target, cache: source }));
      assert.throws(() => journal.apply(data, { target, cache: source.events }));
    }
  }
  const altered = Buffer.from(data);
  altered[37] ^= 0x40;
  assert.throws(() => open.apply(altered, { target, cache }));
  assert.throws(() => end.apply(altered, { target, cache }));
  assert.equal(open.apply(data, { target, cache }).pin, target);
});

test('empty updates require genuine checked journals with the same policy', () => {
  const { root, open } = build();
  const data = root.update({ cached: true }), target = root.pin;
  const same = new Journal({ policy: equivalent, receiver: 'other' });
  assert.equal(root.apply(data, { target, cache: same }), root);
  const different = new Journal({ policy: { ...policy, rules: [] }, receiver: 'other' });
  class Subclass extends Journal {}
  for (const cache of [different, open, Object.create(Journal.prototype), new Proxy(same, {}),
    new Subclass({ policy, receiver: 'other' }), { events: [], snapshot: same.snapshot }]) {
    assert.throws(() => root.apply(data, { target, cache }));
  }
});

test('a derived cache can supply the next withdrawal while older readers retain the conflict', () => {
  const { root, open, held, end, cache } = build();
  const start = new Watch(open, ['ready']);
  const alert = held.update({ since: open.pin, cached: true });
  assert.throws(() => start.advance(alert, { target: held.pin, cache }));
  const active = start.advance(alert, { target: held.pin, cache: held }).watch;
  const copy = root.apply(end.update({ cached: true }), { target: end.pin, cache });
  const fix = end.update({ since: held.pin, cached: true });
  const result = active.advance(fix, { target: end.pin, cache: copy });
  assert.equal(active.receipt('ready').status, 'conflict');
  assert.equal(result.watch.receipt('ready').status, 'supported');
  assert.equal(result.report.events, 1);
  assert.deepEqual(result.report, active.follow(end, { target: end.pin }).report);
});

test('one new event at the journal limit works from the oldest and newest retry bases', () => {
  const receiver = 'limit';
  const root = new Journal({ policy, receiver });
  const lab = new Writer({ agent: 'lab', policy: root.policyId, sources: policy.sources });
  const ids = Array.from({ length: 2047 }, () => lab.assert('passed', 'Same lab'));
  const boundaries = ids.map(id => commit(id));
  const saved = new Journal({ policy, receiver, events: lab.packet().events, boundaries });
  const fix = lab.retract(ids[0], 'Remove obsolete evidence');
  const events = lab.packet().events;
  const end = new Journal({ policy, receiver, events, boundaries: [...boundaries, commit(fix)] });
  const cache = new Journal({ policy, receiver: 'other', events, boundaries: [gap(...ids, fix)] });
  const tail = end.update({ since: saved.pin, cached: true });
  assert.equal(tail.length, 37);
  const options = { target: end.pin, cache };
  const result = saved.apply(tail, options);
  for (const since of [root.pin, saved.pin, end.pin]) {
    const frame = end.update({ since, cached: true });
    assert.equal(result.apply(frame, options), result);
  }
  assert.throws(() => saved.apply(Buffer.concat([tail, tail.subarray(36)]), options));
  assert.deepEqual(result.update(), end.update());
});
