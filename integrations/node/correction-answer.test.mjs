import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import {
  correctionAnswer as answer, renderCorrectionAnswer as render, verifyCorrectionAnswer as verify,
} from './correction-answer.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const goal = 'east.ready', receiver = 'desk', review = 'c'.repeat(32), write = 7;
const policy = { name: 'maps', sources: { qa: [goal, 'west.ready'], ops: [goal] }, rules: [] };
const wire = row => Buffer.from(encode(row));
const digest = row => createHash('sha256').update(encode(row)).digest('hex');
const commit = (...events) => ({ kind: 'commit', events });
const reject = fn => assert.throws(fn, e => e.constructor === Error &&
  e.message === 'Current correction answer unavailable.' && !('cause' in e));

function setup() {
  const policyId = new Journal({ policy, receiver }).policyId;
  const writer = agent => new Writer({ policy: policyId, sources: policy.sources, agent });
  const qa = writer('qa'), ops = writer('ops');
  const boundaries = [commit(qa.assert('!' + goal, 'Private failure'))];
  const journal = () => new Journal({
    policy, receiver, boundaries, events: [...qa.packet().events, ...ops.packet().events],
  });
  const before = journal();
  const edit = {
    conversation: 'private-task', sequence: 1, stage: 'short', writer: 'qa',
    target: 'qa:1', request: 'Private request', replacement: goal, evidence: 'Private note 📍',
  };
  const events = [qa.retract(edit.target, edit.evidence), qa.assert(goal, edit.evidence)];
  boundaries.push(commit(...events));
  const after = journal();
  const format = 'premisewire/correction-edit/1';
  const change = {
    format, context: digest([format, review, write, edit]), goal, events, before: before.pin,
    after: after.pin, prior: 'refuted', status: 'supported',
  };
  const packet = wire(change);
  const grant = (current = after, generation = 5) => ({
    scope: 'correction-answer', receiver, goal, after: after.pin, pin: current.pin, generation,
  });
  const args = (current = after, latest = () => grant(current)) =>
    [packet, before, after, current, edit, review, write, latest];
  const append = (...ids) => {
    boundaries.push(commit(...ids));
    return journal();
  };
  return { before, after, change, args, append, qa, ops, grant, packet, edit };
}

test('a fresh grant discloses the checked status and counts without evidence or source IDs', () => {
  const { args, grant, change, after } = setup();
  let reads = 0;
  const input = args(after, () => { reads++; return grant(); });
  const expected = {
    format: 'premisewire/correction-answer/1', correction: digest(change), receiver, goal,
    after: after.pin, pin: after.pin, generation: 5, at_edit: 'supported',
    status: 'supported', support: 1, opposition: 0,
  };
  assert.deepEqual(answer(...input), expected);
  assert.equal(reads, 2);
  assert.deepEqual(verify(new Uint8Array(wire(expected)), ...input), expected);
  assert.equal(reads, 4);
  assert.equal(render(...input), 'Current east.ready    supported\nActive reports    1 for, 0 against');
  assert.equal(reads, 6);
  assert.doesNotMatch(wire(expected).toString(), /[Pp]rivate|qa:|ops:|📍/);
});

test('each active assertion counts once and independent disagreement survives later corrections', () => {
  const { args, append, qa, ops } = setup();
  function expect(current, status, support, opposition) {
    const row = answer(...args(current));
    assert.deepEqual([row.status, row.support, row.opposition], [status, support, opposition]);
    assert.equal(current.visibility(goal).after, row.status);
    assert.equal(render(...args(current)), 'Current east.ready    ' + status +
      '\nActive reports    ' + support + ' for, ' + opposition + ' against\nAt correction    supported');
  }
  expect(append(qa.assert('west.ready', 'Neighbor')), 'supported', 1, 0);
  expect(append(ops.assert('!' + goal, 'Separate check')), 'conflict', 1, 1);
  expect(append(qa.assert(goal, 'Repeat')), 'conflict', 2, 1);
  expect(append(qa.retract('qa:3', 'Old result')), 'conflict', 1, 1);
  expect(append(qa.retract('qa:5', 'Recheck')), 'refuted', 0, 1);
  expect(append(ops.retract('ops:1', 'Withdrawn')), 'unknown', 0, 0);
});

test('a lost update can be reapplied while a delayed grant or cached answer stays stale', () => {
  const { args, grant, after, append, ops } = setup();
  const cached = wire(answer(...args()));
  const later = append(ops.assert('!' + goal, 'Another source'));
  const current = append(ops.retract('ops:1', 'Test data'));
  const restored = after.apply(current.update({ since: after.pin }), { target: current.pin });
  assert.deepEqual(answer(...args(restored)), answer(...args(current)));
  reject(() => render(...args(after, () => grant(current))));
  reject(() => answer(...args(later, () => grant(current))));
  reject(() => verify(cached, ...args(current)));
  reject(() => verify(cached, ...args(after, () => grant(after, 6))));
  assert.equal(answer(...args(current, () => grant(current, 2147483647))).generation, 2147483647);
});

test('the same events with other publication boundaries do not include the original correction', () => {
  const { args, before, after } = setup();
  const fork = new Journal({ policy, receiver, events: after.events,
    boundaries: [...before.boundaries, commit('qa:2'), commit('qa:3')] });
  assert.equal(fork.snapshot, after.snapshot);
  const other = new Journal({ policy, receiver: 'other', events: after.events, boundaries: after.boundaries });
  for (const target of [before, fork, other, new Proxy(after, {}), Object.create(Journal.prototype)]) {
    reject(() => answer(...args(target)));
  }
  const input = args();
  for (const [i, value] of [[0, wire({})], [1, after], [2, fork], [4, { ...input[4], stage: 'all' }],
    [5, 'b'.repeat(32)], [6, write + 1]]) {
    reject(() => render(...input.with(i, value)));
  }
});

test('permission refusals and changed grants never reveal private callback details', () => {
  const { args, grant, after } = setup();
  let accesses = 0;
  const accessor = { ...grant(), get pin() { accesses++; return after.pin; } };
  for (const state of [null, accessor, new Proxy(grant(), {}), Object.create(grant()),
    ...[{ extra: 1 }, { receiver: 'other' }, { goal: 'west.ready' }, { scope: 'correction-write' },
      { pin: 'a'.repeat(64) }, { after: 'f'.repeat(64) }, { generation: 0 }, { generation: true },
      { generation: 2147483648 }].map(change => ({ ...grant(), ...change }))]) {
    reject(() => render(...args(after, () => state)));
  }
  assert.equal(accesses, 0);
  for (const latest of [null, async () => grant(), function* () { yield grant(); },
    () => { throw new Error('Private account details'); }]) {
    reject(() => answer(...args(after, latest)));
  }
  const reused = grant();
  let reads = 0;
  reject(() => render(...args(after, () => {
    if (++reads === 2) reused.generation++;
    return reused;
  })));
  assert.equal(reads, 2);
});

test('mutating any host bytes or intent on either permission sample prevents delivery', () => {
  for (const turn of [1, 2]) for (const field of ['edit', 'answer', 'packet', 'revoked']) {
    const { args, packet, edit, grant, after } = setup();
    const bytes = wire(answer(...args()));
    let reads = 0;
    reject(() => verify(bytes, ...args(after, () => {
      if (++reads === turn) {
        if (field === 'edit') edit.request += ' changed';
        if (field === 'answer') bytes.fill(0);
        if (field === 'packet') packet.fill(0);
        if (field === 'revoked') return null;
      }
      return grant();
    })));
    assert.equal(reads, turn);
  }
});

test('only the exact canonical current answer bytes can be verified', () => {
  const { args } = setup();
  const row = answer(...args()), bytes = wire(row);
  for (const input of [null, undefined, bytes.toString(), new Uint16Array(2), Buffer.alloc(1025),
    Buffer.from(bytes + '\n'), Buffer.from('{"support":1,' + bytes.toString().slice(1)),
    ...[{ status: 'unknown' }, { at_edit: 'conflict' }, { correction: 'a'.repeat(64) },
      { support: 2 }, { extra: 'Private note' }].map(change => wire({ ...row, ...change }))]) {
    reject(() => verify(input, ...args()));
  }
  reject(() => answer(...args(), true));
  reject(() => render(...args().slice(0, -1)));
  reject(() => verify(bytes, ...args(), null));
});
