import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { traceChanges, verifyChanges } from './changes.mjs';
import { Writer } from './writer.mjs';

const hash = value => createHash('sha256').update(encode(value)).digest('hex');

// Each string asserts p or !p. An integer retracts a local event.
function fixture(streams, seen = {}) {
  const sources = Object.fromEntries(Object.keys(streams).map(name => [name, ['p']]));
  const policy = { name: 'desk', sources, rules: [] };
  const pid = hash(['premisewire/1', policy.name, sources, []]);
  const opening = {}, end = {}, events = [];
  for (const [agent, stream] of Object.entries(streams)) {
    const writer = new Writer({ policy: pid, sources, agent });
    stream.forEach((value, index) => {
      if (typeof value === 'string') writer.assert(value, 'Private item 📙');
      else writer.retract(agent + ':' + value, 'Correction');
      if (seen[agent] === index + 1) Object.assign(opening, writer.cursor());
    });
    events.push(...writer.packet().events);
    Object.assign(end, writer.cursor());
  }
  return {
    policy, events, opening, goal: 'p', order: null,
    before_snapshot: hash([pid, opening]), after_snapshot: hash([pid, end]),
  };
}

test('both possible paths have first witnesses and a trusted order pins just one', () => {
  const host = fixture({ b: ['!p', 1], a: ['p'] });
  const report = traceChanges(host);
  const yes = ['a:1', 'b:1', 'b:2'], no = ['b:1', 'b:2', 'a:1'];
  assert.equal(report.orders, '3');
  assert.deepEqual(report.findings.conflict, { result: 'sometimes', count: '2', yes, no });
  assert.deepEqual(report.findings.returned.no, ['b:1', 'a:1', 'b:2']);
  assert.equal(report.findings.evidence_only.result, 'never');
  const first = { ...host, order: yes };
  const second = { ...host, order: no };
  const wire = encode(traceChanges(first));
  assert.equal(wire.includes('Private'), false);
  const checked = verifyChanges(Buffer.from(wire + '\n'), first);
  assert.deepEqual(checked.steps.map(s => s.status), ['supported', 'conflict', 'supported']);
  assert.throws(() => verifyChanges(wire, second));
  assert.throws(() => verifyChanges(wire, host));
  assert.equal(traceChanges(second).findings.conflict.result, 'never');
  for (const order of [[], Array(3), ['a:1', 'b:2', 'b:1'], ['b:1', 'b:2', 'b:1']]) {
    assert.throws(() => traceChanges({ ...host, order }));
  }
});

test('an opening conflict counts even in an empty interval and a duplicate proof is evidence', () => {
  const streams = { constructor: ['p', '!p', 'p', 3] };
  const empty = fixture(streams, { constructor: 4 });
  const report = traceChanges(empty);
  assert.equal(report.orders, '1');
  assert.deepEqual(report.findings.conflict, { result: 'always', count: '1', yes: [], no: null });
  assert.deepEqual(report.findings.changed.no, []);
  const host = fixture(streams, { constructor: 2 });
  const changed = traceChanges(host);
  assert.equal(changed.evidence_changed, false);
  assert.equal(changed.findings.evidence_only.result, 'always');
  assert.equal(changed.findings.returned.result, 'never');
  const withRetraction = fixture({ a: ['p', 'p', 1] }, { a: 2 });
  const replacement = traceChanges(withRetraction);
  assert.equal(replacement.evidence_changed, true);
  assert.equal(replacement.findings.evidence_only.result, 'always');
  assert.equal(replacement.after, 'supported');
});

test('replay checks pins, complete input, exact witness and canonical wire', () => {
  const host = fixture({ a: ['p', 'p'], b: ['!p', 1] }, { a: 1 });
  const report = traceChanges(host);
  const wire = encode(report);
  assert.deepEqual(verifyChanges(wire, host), report);
  for (const change of [
    h => { h.before_snapshot = h.after_snapshot; },
    h => { h.after_snapshot = h.before_snapshot; },
    h => { h.events[0].evidence = 'Edited'; },
    h => { h.events.pop(); },
    h => { h.opening.a[1] = '0'.repeat(64); h.before_snapshot = hash([h.events[0].prev, h.opening]); },
    h => { h.policy.name = 'edited'; },
    h => { h.goal = '!p'; },
  ]) {
    const modified = structuredClone(host);
    change(modified);
    assert.throws(() => verifyChanges(wire, modified));
  }
  // A different legal example still fails the deterministic witness check.
  report.findings.conflict.yes = ['b:1', 'b:2', 'a:2'];
  for (const wrong of [
    encode(report), encode({ ...report, orders: 3 }), wire + '\n\n',
    '{"goal":"p",' + wire.slice(1), Buffer.from([0xff]), Buffer.alloc(1024 * 1024 + 1),
  ]) assert.throws(() => verifyChanges(wrong, host));
});

test('BigInt counts at the position limit and a long ordered history beyond it', () => {
  const series = Array(15).fill('p');
  const large = traceChanges(fixture({ a: series, b: series, c: series }));
  const factorial = n => n === 0n ? 1n : n * factorial(n - 1n);
  const expected = factorial(45n) / (factorial(15n) ** 3n);
  assert(expected > BigInt(Number.MAX_SAFE_INTEGER));
  assert.equal(large.positions, 4096);
  assert.equal(large.orders, String(expected));
  assert.equal(large.findings.changed.count, large.orders);
  assert.throws(() => traceChanges(fixture({ a: series, b: series, c: [...series, 'p'] })));
  const host = fixture({ a: Array(2048).fill('p') });
  assert.throws(() => traceChanges(host));
  host.order = host.events.map(e => 'a:' + e.seq);
  assert.equal(traceChanges(host).steps.length, 2048);
});
