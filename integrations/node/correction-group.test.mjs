import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionGroup as verify } from './correction-group.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const wire = value => Buffer.from(encode(value));
const digest = value => createHash('sha256').update(encode(value)).digest('hex');
const reject = (...args) => assert.throws(() => verify(...args), error =>
  error.constructor === Error && error.message === 'Current correction group unavailable.' &&
  !('cause' in error));

function fixture(size = 2) {
  const receiver = 'desk', goals = Array.from({ length: size }, (_, i) => 'tile' + i + '.ready');
  const policy = { name: 'maps', sources: { qa: goals, audit: goals }, rules: [] };
  const writer = agent => new Writer({
    policy: new Journal({ policy, receiver }).policyId, sources: policy.sources, agent,
  });
  const qa = writer('qa'), audit = writer('audit');
  const boundaries = [], approvals = [], grants = [];
  function commit(...events) {
    boundaries.push({ kind: 'commit', events });
    return new Journal({
      policy, receiver, boundaries, events: [...qa.packet().events, ...audit.packet().events],
    });
  }
  goals.forEach((goal, i) => {
    const target = qa.assert('!' + goal, 'Private preview');
    const before = commit(target);
    const edit = {
      conversation: 'map-' + i, sequence: i + 1, stage: 'all', writer: 'qa', target,
      request: 'Review tile ' + i, replacement: goal, evidence: 'Private correction 📍',
    };
    const events = [qa.retract(target, edit.evidence), qa.assert(goal, edit.evidence)];
    const after = commit(...events), reviewId = 'c'.repeat(32), generation = 5;
    const format = 'premisewire/correction-edit/1';
    const change = {
      format, context: digest([format, reviewId, generation, edit]), events,
      goal, before: before.pin, after: after.pin, prior: 'refuted', status: 'supported',
    };
    approvals.push({ data: wire(change), before, after, edit, reviewId, generation });
    grants.push({ correction: digest(change), goal, after: after.pin, generation: i + 10 });
  });
  const current = commit(audit.assert('!' + goals.at(-1), 'Independent failure'));
  const pin = current.pin;
  const state = { scope: 'correction-group', receiver, pin, grants };
  const answers = grants.map((grant, i) => ({
    format: 'premisewire/correction-answer/1', ...grant, receiver, pin, at_edit: 'supported',
    status: i === size - 1 ? 'conflict' : 'supported', support: 1, opposition: Number(i === size - 1),
  }));
  const expected = { format: 'premisewire/correction-group/1', receiver, pin, answers };
  const bytes = wire(expected);
  return { bytes, expected, approvals, current, state, latest: () => state };
}

test('one common pin and two whole grants cover 1, 2 and 32 distinct approvals', () => {
  for (const size of [1, 2, 32]) {
    const { bytes, expected, approvals, current, state } = fixture(size);
    let calls = 0;
    const actual = verify(new Uint8Array(bytes), approvals, current, () => {
      calls++;
      return structuredClone(state);
    });
    assert.deepEqual(actual, expected);
    assert.equal(calls, 2);
    actual.answers[0].support++;
    assert.deepEqual(wire(expected), bytes);
    assert.doesNotMatch(bytes.toString(), /Private|📍|qa:|map-/);
  }
});

test('an empty, oversized or repeated set of approvals cannot authorize a group', () => {
  const { approvals, expected, current, state } = fixture();
  for (const size of [0, 2, 33]) {
    const copy = item => Array(size).fill(item);
    const packet = wire({ ...expected, answers: copy(expected.answers[0]) });
    reject(packet, copy(approvals[0]), current, () => ({ ...state, grants: copy(state.grants[0]) }));
  }
});

test('each grant must name the ordered correction, goal, closing pin and display generation', () => {
  const { approvals, current, bytes, state, latest } = fixture();
  reject(bytes, approvals.toReversed(), current, latest);
  reject(bytes, approvals, current, () => ({ ...state, grants: state.grants.toReversed() }));
  for (const delta of [{ scope: 'correction-answer' }, { receiver: 'other' },
    { pin: approvals[1].after.pin }, { grants: state.grants.slice(1) }, { extra: true }]) {
    reject(bytes, approvals, current, () => ({ ...state, ...delta }));
  }
  for (const delta of [{ correction: 'b'.repeat(64) }, { after: current.pin }, { goal: 'other' },
    { generation: true }, { generation: 0 }, { generation: 11 }, { extra: 'private' }]) {
    const grants = [{ ...state.grants[0], ...delta }, state.grants[1]];
    reject(bytes, approvals, current, () => ({ ...state, grants }));
  }
});

test('a changed or withdrawn final grant withholds every answer', () => {
  for (const action of ['revoke', 'renew', 'reorder', 'publish', 'throw']) {
    const { approvals, current, bytes, state } = fixture();
    let calls = 0;
    reject(bytes, approvals, current, () => {
      if (++calls === 2) {
        if (action === 'throw') throw new Error('Private account');
        if (action === 'revoke') return null;
        if (action === 'renew') state.grants[0].generation++;
        if (action === 'reorder') state.grants.reverse();
        if (action === 'publish') state.pin = approvals[1].after.pin;
      }
      return state;
    });
    assert.equal(calls, 2);
  }
});

test('exact packet and row recomputation exclude ambiguous JSON and mixed publications', () => {
  const { approvals, current, expected, latest, bytes } = fixture();
  const { answers } = expected;
  for (const invalid of [null, bytes.toString(), Buffer.alloc(32769), Buffer.from(bytes + '\n'),
    Buffer.from('{"receiver":"desk",' + bytes.toString().slice(1)),
    wire({ ...expected, extra: 1 }), wire({ ...expected, format: 'other' }),
    wire({ ...expected, answers: answers.toReversed() }), wire({ ...expected, answers: answers.slice(1) })]) {
    reject(invalid, approvals, current, latest);
  }
  for (const change of [{ pin: approvals[0].after.pin }, { correction: answers[1].correction },
    { status: 'unknown' }, { support: true }, { opposition: 2 }, { extra: 1 }]) {
    reject(wire({ ...expected, answers: [{ ...answers[0], ...change }, answers[1]] }),
      approvals, current, latest);
  }
  reject(bytes, approvals, approvals[1].after, latest);
  reject(bytes, approvals, new Proxy(current, {}), latest);
  reject(bytes, approvals, current, latest, null);
});

test('approval order, journals, intent and bytes must survive both callbacks', () => {
  for (const turn of [1, 2]) for (const field of [
    'packet', 'data', 'edit', 'reviewId', 'generation', 'before', 'after', 'record', 'order',
  ]) {
    const { bytes, approvals, current, state } = fixture();
    let calls = 0;
    reject(bytes, approvals, current, () => {
      if (++calls === turn) {
        const row = approvals[0];
        if (field === 'packet') bytes.fill(0);
        if (field === 'data') row.data.fill(0);
        if (field === 'edit') row.edit.evidence += ' changed';
        if (field === 'reviewId') row.reviewId = 'e'.repeat(32);
        if (field === 'generation') row.generation++;
        if (field === 'before' || field === 'after') row[field] = current;
        if (field === 'record') approvals[0] = { ...row };
        if (field === 'order') approvals.reverse();
      }
      return state;
    });
    assert.equal(calls, turn);
  }
});

test('plain approval records and grants exclude getters, proxies, hidden fields and sparse arrays', () => {
  const { bytes, approvals, current, latest, state } = fixture();
  let calls = 0;
  const row = approvals[0];
  const getter = () => { calls++; return row.edit; };
  const array = Object.defineProperty(approvals.slice(), 0, { get: getter });
  for (const list of [array, new Proxy(approvals, {}), new Array(2), [row, row, undefined],
    ...[new Proxy(row, {}), Object.create(row), { ...row, extra: 1 },
      Object.defineProperty({ ...row }, 'edit', { get: getter }),
      Object.defineProperty({ ...row }, 'hidden', { value: 1 }),
      { ...row, before: new Proxy(row.before, {}) }].map(bad => [bad, approvals[1]])]) {
    reject(bytes, list, current, latest);
  }
  for (const read of [null, async () => state, function* () { yield state; }, new Proxy(latest, {}),
    () => ({ ...state, get grants() { calls++; return state.grants; } })]) {
    reject(bytes, approvals, current, read);
  }
  assert.equal(calls, 0);
});
