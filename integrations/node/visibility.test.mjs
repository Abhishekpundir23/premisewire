import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { traceVisibility, verifyVisibility } from './visibility.mjs';
import { Writer } from './writer.mjs';

const hash = obj => createHash('sha256').update(encode(obj)).digest('hex');
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });

// A string asserts a literal, an integer withdraws that writer's assertion.
function fixture(streams, boundaries, saved = {}) {
  const sources = Object.fromEntries(Object.keys(streams).map(agent => [agent, ['p', 'q']]));
  const policy = { name: 'session', sources, rules: [] };
  const pid = hash(['premisewire/1', policy.name, sources, []]);
  const opening = {}, closing = {}, events = [];
  for (const [agent, stream] of Object.entries(streams)) {
    const writer = new Writer({ policy: pid, sources, agent });
    stream.forEach((value, i) => {
      if (typeof value === 'string') writer.assert(value, 'Private evidence 📁');
      else writer.retract(agent + ':' + value, 'Withdrawn');
      if (saved[agent] === i + 1) Object.assign(opening, writer.cursor());
    });
    events.push(...writer.packet().events);
    Object.assign(closing, writer.cursor());
  }
  return {
    goal: 'p', policy, opening, events, boundaries,
    before_snapshot: hash([pid, opening]), after_snapshot: hash([pid, closing]),
  };
}

test('the same correction can be visible, hidden in one commit or unrecorded', () => {
  const host = fixture({ a: ['p'], b: ['!p', 1] }, [commit('b:1'), commit('b:2')], { a: 1 });
  const observed = traceVisibility(host);
  assert.deepEqual(observed.findings, {
    changed: 'yes', returned: 'yes', conflict: 'yes', evidence_only: 'no',
  });
  assert.deepEqual(observed.steps.map(s => s.status), ['conflict', 'supported']);
  assert.deepEqual(observed.steps.map(s => s.interior), [[], []]);
  assert.equal(observed.steps[0].snapshot, fixture({ a: ['p'], b: ['!p'] }, []).after_snapshot);
  assert.equal(observed.steps[1].snapshot, host.after_snapshot);
  assert.equal(observed.evidence_changed, false);
  const wire = encode(observed);
  assert(!wire.includes('Private'));
  assert.deepEqual(verifyVisibility(Buffer.from(wire + '\n'), host), observed);

  const together = { ...host, boundaries: [commit('b:1', 'b:2')] };
  const one = traceVisibility(together);
  assert.equal(one.complete, true);
  assert.deepEqual(one.steps[0].interior, ['conflict']);
  assert.equal(one.steps[0].change, 'none');
  assert.deepEqual(new Set(Object.values(one.findings)), new Set(['no']));
  assert.throws(() => verifyVisibility(wire, together));

  const missing = { ...host, boundaries: [gap('b:1', 'b:2')] };
  const unobserved = traceVisibility(missing);
  assert.equal(unobserved.complete, false);
  assert.deepEqual(unobserved.steps[0].interior, ['conflict']);
  assert.deepEqual(new Set(Object.values(unobserved.findings)), new Set(['unknown']));
  assert.throws(() => verifyVisibility(encode(one), missing));
});

test('gaps preserve demonstrated findings but cannot prove an evidence-only commit', () => {
  const host = fixture({ a: ['p', 'p', '!p', 3] },
    [gap('a:2'), gap('a:3'), commit('a:4')], { a: 1 });
  const result = traceVisibility(host);
  assert.equal(result.complete, false);
  assert.deepEqual(result.steps.map(s => s.change), ['evidence', 'verdict', 'verdict']);
  assert.deepEqual(result.findings, {
    changed: 'yes', returned: 'yes', conflict: 'yes', evidence_only: 'unknown',
  });
  host.boundaries[0] = commit('a:2');
  assert.equal(traceVisibility(host).findings.evidence_only, 'yes');
});

test('replacing evidence differs from canceling an assertion or updating an unrelated fact', () => {
  const host = fixture({ a: ['p', 'p', 1, 'q', 4] }, [commit('a:2', 'a:3'), commit('a:4', 'a:5')], { a: 1 });
  const report = traceVisibility(host);
  assert.deepEqual(report.steps.map(s => s.change), ['evidence', 'none']);
  assert.deepEqual(report.steps.map(s => s.interior), [['supported'], ['supported']]);
  assert.equal(report.evidence_changed, true);
  assert.equal(report.findings.evidence_only, 'yes');
  assert.equal(report.findings.changed, 'no');
  const empty = traceVisibility(fixture({ constructor: ['p', '!p'] }, [], { constructor: 2 }));
  assert.equal(empty.findings.conflict, 'yes');
  assert.equal(empty.complete, true);
  assert.equal(empty.before_snapshot, empty.after_snapshot);
  assert.deepEqual(empty.steps, []);
});

test('order within one group respects numeric sequences and ignores writer interleavings', () => {
  const first = Array.from({ length: 10 }, (_, i) => 'a:' + (i + 1));
  const host = fixture({ 'a-': ['!p'], a: Array(10).fill('p') }, [commit('a-:1', ...first)]);
  const report = traceVisibility(host);
  assert.deepEqual(report.steps[0].events, [...first, 'a-:1']);
  assert.deepEqual(report.steps[0].interior, ['conflict', 'refuted', 'supported']);
  const other = { ...host, boundaries: [commit(...first, 'a-:1')] };
  assert.deepEqual(verifyVisibility(encode(report), other), report);
  assert.deepEqual(host.boundaries[0].events, ['a-:1', ...first]);
});

test('check both pinned histories, complete dense groups and exact wire bytes', () => {
  const host = fixture({ a: ['p', 'p', 2] }, [commit('a:2', 'a:3')], { a: 1 });
  for (const boundaries of [
    null, {}, [], Array(1), [commit()], [gap()], [false], [{ kind: 'unknown', events: ['a:2', 'a:3'] }],
    [{ kind: 'commit', events: Array(2) }], [{ kind: 'gap', events: 'a:2' }],
    [{ ...commit('a:2', 'a:3'), extra: true }], [commit('a:2')], [commit('a:3', 'a:2')],
    [commit('a:3'), commit('a:2')], [commit('a:1', 'a:2')], [commit('a:2', 'a:2')],
    [commit('a:2', 'a:3'), gap('a:4')], [commit('a:2', {})],
  ]) assert.throws(() => traceVisibility({ ...host, boundaries }));
  const report = traceVisibility(host), wire = encode(report);
  for (const change of [
    h => { h.before_snapshot = h.after_snapshot; },
    h => { h.after_snapshot = h.before_snapshot; },
    h => { h.goal = 'q'; },
    h => { h.events[0].evidence = 'Altered'; },
    h => { h.opening.a[1] = '0'.repeat(64); },
    h => { h.policy.name = 'other'; },
  ]) {
    const modified = structuredClone(host);
    change(modified);
    assert.throws(() => verifyVisibility(wire, modified));
  }
  report.steps[0].interior = [];
  for (const altered of [
    encode(report), wire + '\n\n', wire + ' ', '{"goal":"p",' + wire.slice(1),
    Buffer.from([0xff]), Buffer.alloc(1024 * 1024 + 1),
  ]) assert.throws(() => verifyVisibility(altered, host));
});

test('each interior must fit both budgets and skipped work consumes neither', () => {
  const streams = {}, groups = [];
  // 8192 positions (skip), 4096 twice (four interior positions left),
  // eight (skip), six (spend the remaining four), four (skip), singleton.
  for (const width of [13, 12, 12, 3, 2, 2, 1]) {
    const ids = [];
    for (let i = 0; i < width; i++) {
      const name = 's' + i;
      const events = streams[name] ??= [];
      ids.push(name + ':' + events.push('p'));
      if (groups.length === 4 && i === 0) ids.push(name + ':' + events.push('p'));
    }
    groups.push(commit(...ids));
  }
  const result = traceVisibility(fixture(streams, groups));
  assert.deepEqual(result.steps.map(s => s.interior), [
    null, ['supported'], ['supported'], null, ['supported'], null, [],
  ]);
  assert.equal(result.complete, true);
  assert.equal(result.findings.conflict, 'no');
  assert.equal(result.findings.changed, 'yes');
  assert.equal(result.steps.at(-1).snapshot, result.after_snapshot);
});
