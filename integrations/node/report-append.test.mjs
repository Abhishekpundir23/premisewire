import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { answerAppend, appendReports } from './report-append.mjs';
import { answerFocus, expandReport, reportFocus } from './report-focus.mjs';
import { answerReport } from './report-menu.mjs';
import { Writer } from './writer.mjs';

const wire = value => Buffer.from(encode(value));
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const reject = run => assert.throws(run, e => e.constructor === Error &&
  e.message === 'Current report unavailable.' && !('cause' in e));
const labels = ['South Shifts', 'North Ferry Stops', 'Lost Parcels', 'North Train Stops', 'Daily Totals'];

function fixture() {
  const receiver = 'desk', goals = labels.map((_, i) => 'route' + i + '.pass');
  const policy = { name: 'dispatch', sources: { qa: goals }, rules: [] };
  const qa = new Writer({
    policy: new Journal({ policy, receiver }).policyId, sources: policy.sources, agent: 'qa',
  });
  const boundaries = [], records = new Map(), calls = [];
  function commit(...events) {
    boundaries.push({ kind: 'commit', events });
    return new Journal({ policy, receiver, boundaries, events: qa.packet().events });
  }
  const grants = goals.map((goal, i) => {
    const target = qa.assert('!' + goal, 'Waiting');
    const before = commit(target), generation = 1, reviewId = 'c'.repeat(32);
    const edit = {
      conversation: 'delivery', stage: 'all', sequence: i + 1, writer: 'qa', target,
      request: 'Check route ' + i, replacement: goal, evidence: 'Verified',
    };
    const events = [qa.retract(target, edit.evidence), qa.assert(goal, edit.evidence)];
    const after = commit(...events), format = 'premisewire/correction-edit/1';
    const data = wire({
      format, context: hash(wire([format, reviewId, generation, edit])),
      before: before.pin, after: after.pin, goal, events, prior: 'refuted', status: 'supported',
    });
    const correction = hash(data);
    records.set(correction, { before, after, edit, data, reviewId, generation });
    return { correction, goal, after: after.pin, generation: 2 };
  });
  const current = commit(qa.assert('!' + goals[2], 'Disputed delivery'));
  const state = { scope: 'correction-group', receiver, pin: current.pin, grants };
  const catalog = grants.map((g, i) => [g.correction, labels[i]]);
  catalog.splice(2, 0, [hash('withheld'), 'North Bus Stops']);
  const latest = () => { calls.push('read'); return state; };
  const resolve = key => { calls.push(key); return records.get(key); };
  function panel(disputes = 1) {
    const answers = state.grants.map(g => ({
      ...g, format: 'premisewire/correction-answer/1', receiver, pin: state.pin, at_edit: 'supported',
      status: g.goal === goals[2] ? 'conflict' : 'supported',
      support: 1, opposition: g.goal === goals[2] ? disputes : 0,
    }));
    return wire({ format: 'premisewire/correction-group/1', receiver, pin: state.pin, answers });
  }
  const args = ['North stops 🚉', 'd'.repeat(32), panel(), current, catalog, latest, resolve];
  const focus = wire(reportFocus(...args));
  const append = wire(appendReports(focus, ...args));
  calls.length = 0;
  return { args, focus, append, calls, state, panel, qa, commit };
}

test('append only missing labels, preserve interleaved slots and verify the same full replies', () => {
  const { args, focus, append, calls, state } = fixture();
  const addition = appendReports(new Uint8Array(focus), ...args);
  assert.deepEqual(calls, ['read', ...state.grants.map(g => g.correction), 'read', 'read']);
  assert.deepEqual(addition, { format: 'premisewire/report-append/1', focus: hash(focus),
    labels: [labels[0], labels[2], labels[4]] });
  assert.deepEqual(JSON.parse(focus).rows, ['Ferry', 'Train']);
  const full = wire(expandReport(focus, ...args));
  const order = [labels[1], labels[3], ...addition.labels];
  for (const [i, label] of order.entries()) {
    const choice = Object.freeze([i + 1, label]);
    const answer = answerAppend(focus, new Uint8Array(append), choice, ...args);
    assert.deepEqual(answer, answerReport(full, label, ...args));
    assert.equal(answer.status, label === 'Lost Parcels' ? 'conflict' : 'supported');
    if (i < 2) assert.deepEqual(answer, answerFocus(focus, label, ...args));
    else reject(() => answerFocus(focus, label, ...args));
  }
  assert.equal(answerAppend(focus, append, null, ...args), null);
  reject(() => answerReport(append, labels[1], ...args));
  reject(() => answerFocus(append, labels[1], ...args));
});

test('a host position, a fragment or a different full name is not a confirmed display slot', () => {
  const { args, focus, append } = fixture();
  for (const pair of [[1, labels[0]], [2, labels[1]], [3, labels[2]], [4, labels[3]],
    [2, 'Train'], [1, labels[1].toUpperCase()], [1, 'North Bus Stops'], [6, labels[4]]]) {
    reject(() => answerAppend(focus, append, pair, ...args));
  }
});

test('a complete first screen permits no supplement, even an empty one', () => {
  const { args } = fixture();
  args[0] = 'What is available?';
  const complete = reportFocus(...args);
  assert.equal(complete.more, false);
  const focus = wire(complete);
  const empty = wire({ format: 'premisewire/report-append/1', focus: hash(focus), labels: [] });
  reject(() => appendReports(focus, ...args));
  reject(() => answerAppend(focus, empty, null, ...args));
});

test('both exact packets and the same turn are required for an answer or a decline', () => {
  const { args, focus, append } = fixture();
  const original = JSON.parse(focus), extra = JSON.parse(append);
  const otherArgs = [args[0], 'e'.repeat(32), ...args.slice(2)];
  const other = wire(reportFocus(...otherArgs));
  const crossed = appendReports(other, ...otherArgs);
  assert.deepEqual(crossed.labels, extra.labels);
  assert.notEqual(crossed.focus, extra.focus);
  for (const bad of [wire(crossed), focus, Buffer.from(append + '\n'),
    wire({ ...extra, labels: extra.labels.toReversed() }), wire({ ...extra, hidden: 'North Bus Stops' }),
    wire({ ...extra, labels: [labels[1], ...extra.labels] }), wire({ ...extra, labels: extra.labels.slice(1) })]) {
    reject(() => answerAppend(focus, bad, null, ...args));
    reject(() => answerAppend(focus, bad, [1, labels[1]], ...args));
  }
  for (const bad of [other, append, wire({ ...original, more: false }),
    wire({ ...original, rows: original.rows.toReversed() }), Buffer.from(focus + '\n')]) {
    reject(() => appendReports(bad, ...args));
    reject(() => answerAppend(bad, append, null, ...args));
  }
  reject(() => answerAppend(other, append, null, ...otherArgs));
  reject(() => appendReports(focus, 'North stop', ...args.slice(1)));
});

test('withdrawal or renewal of a later row and revised evidence invalidate the whole screen', () => {
  for (const event of ['withdraw', 'renew', 'correct']) {
    const { args, focus, append, state, panel, qa, commit } = fixture();
    if (event === 'withdraw') state.grants.pop();
    if (event === 'renew') state.grants.at(-1).generation++;
    if (event === 'correct') {
      args[3] = commit(qa.assert('!route2.pass', 'Further evidence'));
      state.pin = args[3].pin;
    }
    args[2] = panel(event === 'correct' ? 2 : 1);
    reject(() => appendReports(focus, ...args));
    reject(() => answerAppend(focus, append, [1, labels[1]], ...args));
    reject(() => answerAppend(focus, append, null, ...args));
    const fresh = wire(reportFocus(...args));
    const next = wire(appendReports(fresh, ...args));
    assert.equal(answerAppend(fresh, next, [1, labels[1]], ...args).label, labels[1]);
    assert.equal(answerAppend(fresh, next, [4, labels[2]], ...args).opposition,
      event === 'correct' ? 2 : 1);
  }
});

test('a late change to a different grant withholds selection and decline at release', () => {
  for (const step of [4, 6]) for (const selection of [[4, labels[2]], null]) {
    const { args, focus, append, state } = fixture();
    let reads = 0;
    args[5] = () => {
      if (++reads === step) state.grants[0].generation++;
      return state;
    };
    reject(() => answerAppend(focus, append, selection, ...args));
    assert.ok(reads >= step);
  }
});

test('callback changes to displayed bytes or the selected pair cannot cross either check', () => {
  const { args, focus, append } = fixture();
  const pass = labels.length + 3;
  for (const step of [1, 2, pass, pass + 1, pass + 2, pass * 2]) {
    for (const field of ['focus', 'append', 'slot', 'name', 'catalog', 'panel']) {
      const first = Buffer.from(focus), second = Buffer.from(append), choice = [2, labels[3]];
      const panel = Buffer.from(args[2]), catalog = structuredClone(args[4]);
      let calls = 0;
      const watch = fn => (...values) => {
        const result = fn(...values);
        if (++calls === step) {
          if (field === 'focus') first.fill(0);
          if (field === 'append') second.fill(0);
          if (field === 'slot') choice[0]++;
          if (field === 'name') choice[1] = labels[0];
          if (field === 'catalog') catalog[2][1] = 'Changed';
          if (field === 'panel') panel.fill(0);
        }
        return result;
      };
      const host = [args[0], args[1], panel, args[3], catalog, watch(args[5]), watch(args[6])];
      reject(() => answerAppend(first, second, choice, ...host));
      assert.equal(calls, step);
    }
  }
  const saved = Buffer.from(focus);
  reject(() => appendReports(saved, ...args.slice(0, 6), id => {
    saved.fill(0);
    return args[6](id);
  }));
});

test('reject ill-formed selections, callbacks and byte lengths before resolving any report', () => {
  const { args, focus, append, calls } = fixture();
  const pair = [1, labels[1]];
  let accessed = false;
  const getter = Object.defineProperty([...pair], '1', { get() { accessed = true; return labels[1]; } });
  for (const value of [undefined, 1, false, labels[1], [], [1], [, labels[1]], [1, ,],
    [true, labels[1]], ['1', labels[1]], [0, labels[1]], [1.1, labels[1]], [33, labels[1]],
    [1, null], [1, 'X'.repeat(65)], [1, 'A  B'], [1, new String(labels[1])], [...pair, 3],
    getter, new Proxy(pair, {}), Object.assign([...pair], { extra: 1 }), { slot: 1, name: labels[1] }]) {
    reject(() => answerAppend(focus, append, value, ...args));
  }
  assert.equal(accessed, false);
  for (const bad of [null, undefined, [], 'bytes', Buffer.alloc(0), Buffer.alloc(4097), new Proxy(focus, {})]) {
    reject(() => appendReports(bad, ...args));
    reject(() => answerAppend(focus, bad, null, ...args));
    reject(() => answerAppend(bad, append, null, ...args));
  }
  for (const bad of [null, async () => {}, function* () {}, new Proxy(args[5], {})]) {
    reject(() => appendReports(focus, ...args.slice(0, 5), bad, args[6]));
    reject(() => answerAppend(focus, append, null, ...args.slice(0, 6), bad));
  }
  reject(() => appendReports(focus, ...args, 1));
  reject(() => answerAppend(focus, append, null, ...args, 1));
  reject(() => answerAppend(focus, append, ...args));
  assert.deepEqual(calls, []);
  reject(() => appendReports(focus, ...args.slice(0, 6), () => { throw new Error('Private lookup'); }));
});
