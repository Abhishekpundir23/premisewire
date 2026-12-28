import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionChange as verify } from './correction-edit.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const format = 'premisewire/correction-edit/1';
const queue = 'b'.repeat(32), generation = 2147483647;
const policy = { name: 'booking', sources: { qa: ['east.ready', 'west.ready'], ops: ['east.ready'] }, rules: [] };
const opening = new Journal({ policy, receiver: 'desk' });
const edit = {
  conversation: 'map-42', sequence: Number.MAX_SAFE_INTEGER, stage: 'expanded', writer: 'qa',
  target: 'qa:1', request: '  Review "East" 📆  ', replacement: 'east.ready', evidence: '  Corrected run • सफल  ',
};
const wire = value => Buffer.from(encode(value));
const commit = (...events) => ({ kind: 'commit', events });

function history({ negative = true, replacement = 'east.ready', other, evidence = edit.evidence,
  extra = false, reverse = false } = {}) {
  const writer = agent => new Writer({ policy: opening.policyId, sources: policy.sources, agent });
  const qa = writer('qa'), ops = writer('ops');
  const journal = boundaries => new Journal({
    policy, receiver: 'desk', boundaries, events: [...qa.packet().events, ...ops.packet().events],
  });
  const initial = [commit(qa.assert(negative ? '!east.ready' : 'east.ready', 'The preview failed.'))];
  if (other) initial.push(commit(ops.assert(other, 'Independent report.')));
  const before = journal(initial);
  const events = [];
  if (reverse) events.push(qa.assert(replacement, evidence));
  events.push(qa.retract(edit.target, evidence));
  if (!reverse && replacement !== null) events.push(qa.assert(replacement, evidence));
  if (extra) events.push(qa.assert('west.ready', evidence));
  const after = journal([...initial, commit(...events)]);
  return { before, after, events, journal };
}

// Construct packets from the caller's asserted intent, even for invalid transitions.
function packet({ before, after, events }, input = edit, id = queue, epoch = generation) {
  const goal = 'east.ready';
  const context = createHash('sha256').update(encode([format, id, epoch, input])).digest('hex');
  return wire({
    format, context, before: before.pin, after: after.pin, goal, events,
    prior: before.visibility(goal).after, status: after.visibility(goal).after,
  });
}

const sample = history();
const { before, after } = sample;
const raw = packet(sample);
const reject = (...args) => assert.throws(() => verify(...args), err => err.constructor === Error);

test('the Python change and Unicode context match one independently replayed commit', () => {
  const expected = {
    format, context: '7a73071211433b589712f2a8cf6696c52ac5efe54ab0dbf9d7eb359c33bc4c55',
    before: 'a5dd0644dec8cbf74d36ad7bea2513968686b45d2a14db397cd8f928d037b605',
    after: '846a88f01ea2c0c1ad2634cbbfd20977ea961916a785207a7033e06da40e3e84',
    goal: 'east.ready', prior: 'refuted', status: 'supported', events: ['qa:2', 'qa:3'],
  };
  const copy = before.apply(after.update({ since: before.pin }), { target: expected.after });
  const first = verify(wire(expected), before, copy, edit, queue, generation);
  assert.deepEqual(first, expected);
  first.events.pop();
  assert.deepEqual(verify(new Uint8Array(raw), before, after, edit, queue, generation), expected);
  assert.deepEqual(wire(expected), raw);
  assert.doesNotMatch(raw.toString(), /Review|Corrected|map-42/);
});

test('withdrawal, negative replacement and surviving independent evidence determine the answer', () => {
  for (const [replacement, other, status] of [
    [null, undefined, 'unknown'], [null, 'east.ready', 'supported'],
    ['!east.ready', undefined, 'refuted'], ['!east.ready', 'east.ready', 'conflict'],
  ]) {
    const row = history({ negative: false, replacement, other });
    const input = { ...edit, replacement, sequence: 1, stage: 'short' };
    const result = verify(packet(row, input, queue, 1), row.before, row.after, input, queue, 1);
    assert.equal(result.prior, 'supported');
    assert.equal(result.status, status);
    assert.equal(result.events.length, replacement === null ? 1 : 2);
  }
});

test('split commits, a gap, unrelated extra work and reversed edits are not one atomic correction', () => {
  const split = sample.journal([...before.boundaries, commit('qa:2'), commit('qa:3')]);
  const gap = sample.journal([...before.boundaries, { kind: 'gap', events: sample.events }]);
  for (const changed of [split, gap]) {
    assert.equal(changed.snapshot, after.snapshot);
    reject(packet({ ...sample, after: changed }), before, changed, edit, queue, generation);
  }
  for (const row of [history({ extra: true }), history({ reverse: true }),
    history({ evidence: edit.evidence + ' ' }), history({ replacement: null })]) {
    reject(packet(row), row.before, row.after, edit, queue, generation);
  }
  const regrouped = new Journal({ policy, receiver: 'desk', events: before.events,
    boundaries: [{ kind: 'gap', events: ['qa:1'] }] });
  assert.equal(regrouped.snapshot, before.snapshot);
  reject(packet({ ...sample, before: regrouped }), regrouped, after, edit, queue, generation);
  reject(raw, before, before, edit, queue, generation);
});

test('a self-consistent packet cannot reassert the old value or replace a different fact', () => {
  for (const replacement of ['!east.ready', 'west.ready']) {
    const row = history({ replacement });
    const input = { ...edit, replacement };
    reject(packet(row, input), row.before, row.after, input, queue, generation);
  }
  for (const target of ['qa:2', 'ops:1', 'qa:2049', 'qa:01', null]) {
    const input = { ...edit, target };
    reject(packet(sample, input), before, after, input, queue, generation);
  }
});

test('original selection, scope, queue, generation and exact bytes stay bound to the packet', () => {
  for (const change of [{ target: 'qa:4' }, { writer: 'ops' }, { stage: 'all' },
    { conversation: 'map-43' }, { sequence: 2 }, { request: edit.request.trim() },
    { replacement: null }, { evidence: edit.evidence.trim() }]) {
    reject(raw, before, after, { ...edit, ...change }, queue, generation);
  }
  reject(raw, before, after, edit, 'a'.repeat(32), generation);
  reject(raw, before, after, edit, queue, generation - 1);
  const value = JSON.parse(raw);
  for (const change of [{ status: 'unknown' }, { prior: 'supported' }, { extra: true },
    { events: ['qa:2'] }, { goal: 'west.ready' }, { after: before.pin }, { format: 'other' }]) {
    reject(wire({ ...value, ...change }), before, after, edit, queue, generation);
  }
  for (const bytes of [raw.toString(), Buffer.from(raw + '\n'), Buffer.concat([raw, Buffer.of(255)]),
    Buffer.from('{"format":"' + format + '",' + raw.toString().slice(1)), Buffer.alloc(1025),
    new Proxy(raw, {}), new Uint16Array(1)]) {
    reject(bytes, before, after, edit, queue, generation);
  }
});

test('strict host fields and identifiers reject invalid values even under a matching context', () => {
  const max = { ...edit, request: '📆'.repeat(512), stage: 'all' };
  assert.equal(verify(packet(sample, max), before, after, max, queue, generation).status, 'supported');
  for (const change of [{ extra: false }, { sequence: 0 }, { sequence: true }, { stage: 'more' },
    { conversation: 'Map' }, { conversation: 'a'.repeat(49) }, { request: max.request + 'a' },
    { request: '　' }, { request: 'x\u202e' }, { request: 'x\n' }]) {
    const input = { ...edit, ...change };
    reject(packet(sample, input), before, after, input, queue, generation);
  }
  for (const id of [queue.toUpperCase(), queue.slice(1), 1, null]) {
    reject(packet(sample, edit, id), before, after, edit, id, generation);
  }
  for (const epoch of [false, 0, -1, 2147483648]) {
    reject(packet(sample, edit, queue, epoch), before, after, edit, queue, epoch);
  }
  reject(raw, before, after, { ...edit, request: '\ud800' }, queue, generation);
  reject(raw, before, after, { ...edit, sequence: 2 ** 53 }, queue, generation);
  reject(raw, before, after, edit, queue, generation, 'extra');
});

test('only plain host data and genuine immutable journals are accepted', () => {
  let reads = 0;
  const getter = { ...edit, get target() { ++reads; return edit.target; } };
  const hidden = Object.defineProperty({ ...edit }, 'note', { value: 1 });
  for (const input of [getter, hidden, { ...edit, [Symbol()]: true }, {}, new Proxy(edit, {})]) {
    reject(raw, before, after, input, queue, generation);
  }
  assert.equal(reads, 0);
  for (const fake of [{ ...after }, new Proxy(after, {}), Object.create(Journal.prototype)]) {
    reject(raw, before, fake, edit, queue, generation);
    reject(raw, fake, after, edit, queue, generation);
  }
});
