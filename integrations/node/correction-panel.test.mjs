import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionPanel as verify } from './correction-panel.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const wire = value => Buffer.from(encode(value));
const digest = value => createHash('sha256').update(encode(value)).digest('hex');
const reject = (...args) => assert.throws(() => verify(...args), error =>
  error.constructor === Error && error.message === 'Current correction panel unavailable.' &&
  !('cause' in error));

// The first and last pairs belong together. The middle report is independent.
function fixture() {
  const receiver = 'desk', goals = ['east.a', 'east.b', 'private.pass', 'west.a', 'west.b'];
  const policy = { name: 'exports', sources: { qa: goals }, rules: [] };
  const qa = new Writer({
    policy: new Journal({ policy, receiver }).policyId, sources: policy.sources, agent: 'qa',
  });
  const boundaries = [], approvals = new Map();
  function commit(...events) {
    boundaries.push({ kind: 'commit', events });
    return new Journal({ policy, receiver, boundaries, events: qa.packet().events });
  }
  const grants = goals.map((goal, i) => {
    const target = qa.assert('!' + goal, 'Internal check');
    const before = commit(target);
    const edit = {
      conversation: 'export', sequence: i + 1, stage: 'all', writer: 'qa', target,
      request: 'Check export ' + i, replacement: goal, evidence: 'New check',
    };
    const events = [qa.retract(target, edit.evidence), qa.assert(goal, edit.evidence)];
    const after = commit(...events), reviewId = 'e'.repeat(32), generation = 1;
    const format = 'premisewire/correction-edit/1';
    const change = {
      format, context: digest([format, reviewId, generation, edit]), goal, events,
      before: before.pin, after: after.pin, prior: 'refuted', status: 'supported',
    };
    const correction = digest(change);
    approvals.set(correction, { before, after, edit, reviewId, generation, data: wire(change) });
    return { correction, goal, after: after.pin, generation: i + 2 };
  });
  const current = commit(qa.assert('!west.b', 'Final inspection')), pin = current.pin;
  const ids = grants.map(g => g.correction);
  const sections = [ids.slice(0, 2), [ids[2]], ids.slice(3)];
  const state = { scope: 'correction-group', receiver, pin, grants: grants.filter((_, i) => i !== 2) };
  const answers = state.grants.map(g => ({
    ...g, format: 'premisewire/correction-answer/1', receiver, pin, at_edit: 'supported',
    status: g.goal === 'west.b' ? 'conflict' : 'supported',
    support: 1, opposition: Number(g.goal === 'west.b'),
  }));
  const expected = { format: 'premisewire/correction-group/1', receiver, pin, answers };
  const calls = [];
  function resolve(id) {
    calls.push(id);
    return approvals.get(id);
  }
  return { sections, grants, current, bytes: wire(expected), expected, state,
    calls, resolve, latest: () => state };
}

test('only host-selected sections are resolved and the peer sees one ordinary group', () => {
  const { bytes, sections, current, state, expected, grants, calls, resolve } = fixture();
  const extra = Array.from({ length: 27 }, (_, i) => [digest(i)]);
  const all = [...extra.slice(0, 10), ...sections, ...extra.slice(10)];
  const latest = () => { calls.push('read'); return structuredClone(state); };
  assert.deepEqual(verify(new Uint8Array(bytes), all, current, latest, resolve), expected);
  assert.deepEqual(calls, ['read', ...sections[0], ...sections[2], 'read', 'read']);
  for (const key of ['correction', 'goal', 'after']) assert.ok(!bytes.includes(grants[2][key]));
  assert.doesNotMatch(bytes.toString(), /"(section|index|position)"|Internal check/);
});

test('one whole section can stand alone with no leading or trailing placeholders', () => {
  const { sections, current, state, expected, calls, resolve } = fixture();
  for (const start of [0, 2]) {
    const pair = { ...expected, answers: expected.answers.slice(start, start + 2) };
    const grant = { ...state, grants: state.grants.slice(start, start + 2) };
    assert.deepEqual(verify(wire(pair), sections, current, () => grant, resolve), pair);
    assert.deepEqual(calls.splice(0), sections[start]);
  }
});

test('invalid layouts fail before either callback and never execute accessors', () => {
  const { bytes, sections, current, calls, resolve } = fixture();
  const [a, b] = sections[0];
  const hidden = Object.defineProperty([a], 'other', { value: true });
  const accessor = Object.defineProperty([a], 0, { get: resolve });
  const many = Array.from({ length: 33 }, (_, i) => digest(i));
  for (const rows of [null, [], [[]], [a, b], [[a, a]], [[a], [b, a]], [new Array(1)],
    [[a.toUpperCase()]], [[a.slice(1)]], [hidden], [accessor], [new Proxy([a], {})],
    [many], [many.slice(0, 10), many.slice(10)], many.map(x => [x])]) {
    reject(bytes, rows, current, resolve, resolve);
  }
  assert.deepEqual(calls, []);
});

test('a partial, reordered, repeated, extra or empty choice cannot open even the first approval', () => {
  const { bytes, sections, current, grants, state, calls, resolve } = fixture();
  const [a, b, c, d, e] = grants;
  for (const selected of [[], [a], [b, c], [a, b, d], [a, b, e], [a, b, e, d], [d, e, a, b],
    [a, b, c, c], [a, b, { ...c, correction: digest('unknown') }]]) {
    reject(bytes, sections, current, () => ({ ...state, grants: selected }), resolve);
  }
  assert.deepEqual(calls, []);
});

test('a malformed last grant or a stale publication stops all lookups', () => {
  const { bytes, sections, current, state, calls, resolve } = fixture();
  for (const delta of [{ receiver: 'other' }, { pin: current.pins[1] }, { scope: 'correction-answer' },
    { grants: null }, { extra: 1 }, { get grants() { return resolve(); } }]) {
    const broken = Object.defineProperties({ ...state }, Object.getOwnPropertyDescriptors(delta));
    reject(bytes, sections, current, () => broken, resolve);
  }
  for (const delta of [{ correction: null }, { goal: '!west.b' }, { goal: 'a'.repeat(65) },
    { goal: 'a..b' }, { goal: ['west.b'] }, { after: 'A'.repeat(64) }, { generation: 0 },
    { generation: 2147483648 }, { generation: true }, { generation: 1.5 }, { extra: 1 }]) {
    const broken = structuredClone(state);
    Object.assign(broken.grants.at(-1), delta);
    reject(bytes, sections, current, () => broken, resolve);
  }
  assert.deepEqual(calls, []);
});

test('the initial grant remains binding through resolution and final verification', () => {
  for (const at of [2, 3]) for (const action of ['withdraw', 'hide', 'renew', 'publish', 'throw']) {
    const { bytes, sections, current, state, resolve } = fixture();
    let samples = 0;
    reject(bytes, sections, current, () => {
      if (++samples === at) {
        if (action === 'withdraw') return null;
        if (action === 'hide') state.grants.splice(2);
        if (action === 'renew') state.grants[0].generation++;
        if (action === 'publish') state.pin = current.pins[1];
        if (action === 'throw') throw new Error('Internal grant failure');
      }
      return state;
    }, resolve);
    assert.equal(samples, at);
  }
  const { bytes, sections, current, state, latest, resolve } = fixture();
  const renewed = structuredClone(state);
  renewed.grants[0].generation--;
  let first = true;
  reject(bytes, sections, current, () => first ? renewed : latest(), id => {
    first = false;
    return resolve(id);
  });
});

test('mutable layout and packet inputs must survive every callback', () => {
  for (const step of [1, 2, 3, 4, 5, 6, 7]) for (const field of ['layout', 'packet']) {
    const { bytes, sections, current, latest, resolve } = fixture();
    let calls = 0;
    const wrap = fn => (...args) => {
      if (++calls === step) {
        if (field === 'layout') sections[1][0] = digest('different hidden section');
        else bytes.fill(0);
      }
      return fn(...args);
    };
    reject(bytes, sections, current, wrap(latest), wrap(resolve));
    assert.equal(calls, step);
  }
});

test('independent approval and packet checks reject mismatches without a smaller retry', () => {
  const { bytes, sections, current, latest, resolve, expected, calls } = fixture();
  for (const lookup of [null, new Proxy(resolve, {}), async () => null, function* () {},
    () => { throw new Error('Internal record'); }, () => resolve(sections[0][1])]) {
    reject(bytes, sections, current, latest, lookup);
  }
  calls.length = 0;
  const wrong = structuredClone(expected);
  wrong.answers[0].support++;
  for (const packet of [wire(wrong), wire({ ...expected, answers: expected.answers.slice(2) }),
    Buffer.from(bytes + '\n')]) {
    reject(packet, sections, current, latest, resolve);
    assert.deepEqual(calls.splice(0), [...sections[0], ...sections[2]]);
  }
  reject(bytes, sections, current, latest, resolve, null);
  reject(bytes, sections, current, async () => null, resolve);
  reject(Buffer.alloc(32769), sections, current, latest, resolve);
  assert.deepEqual(calls, []);
});
