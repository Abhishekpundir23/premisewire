import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import {
  answerBuildFollowup, planBuildFollowup, verifyBuildFollowup, verifyBuildFollowupAnswer,
} from './build-followup.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = obj => Buffer.from(encode(obj));
const hash = obj => createHash('sha256').update(packet(obj)).digest('hex');

function history(width, groups) {
  const names = width === 2 ? ['Build', 'Unit'] :
    Array.from({ length: width }, (_, i) => 'Test ' + String(i + 1).padStart(2, '0'));
  const base = {
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40),
    jobs: Object.fromEntries(names.map(name => [name, null])),
  };
  const done = new Set();
  return [[], ...groups].map(group => {
    for (const i of group) done.add(i);
    return _captureFromRows(base, {
      attempt: 1, status: done.size === width ? 'completed' : 'in_progress',
      conclusion: done.size === width ? 'success' : null,
    }, names.map((_, i) => [101 + i, done.has(i + 1) ? 'completed' : 'queued',
      done.has(i + 1) ? 'success' : null]));
  });
}

function permission(basis, first, archive = 'qa', revision = 1) {
  const scope = { archive, revision, explanation: hash(basis) };
  const row = { format: 'premisewire/build-publications/1', ...scope, question: basis.question, first };
  const grant = { format: 'premisewire/build-lookup/1', ...scope, record: hash(row) };
  return { row, grant };
}

function request(width = 2, a = [[1, 2]], b = a, first = [1, 2], modes = {}) {
  const left = history(width, a), right = history(width, b);
  const expected = pinBuild(left, right, modes);
  const report = explainBuild(left, right, expected);
  const { row, grant } = permission(report, first);
  const args = [packet(report), left, right, expected, grant, () => row];
  return { row, args: [packet(answerBuild(...args)), ...args] };
}

function followup(args, positions, ...scope) {
  const plan = planBuildFollowup(...args);
  const { row, grant } = permission(plan, positions, ...scope);
  return { plan, row, inputs: [packet(plan), ...args, grant, () => row] };
}

test('check the two-desk demo and read the first record on both sides of each new lookup', () => {
  const { args, row } = request();
  const calls = [];
  args[6] = function () {
    assert.equal(arguments.length, 0);
    calls.push('qa');
    return row;
  };
  const { plan, inputs, row: next } = followup(args, [1, 2], 'release');
  assert.deepEqual(calls.splice(0), ['qa']);
  assert.equal(plan.candidates, 1);
  assert.equal(plan.additional, 2);
  assert.deepEqual(plan.question, { side: 'right', jobs: [1, 2], interval: [1, 2] });
  assert.equal(hash(plan), '1d4f8a3c60a0140ba41ad65fbc1b20c021c96c0603972f27d4c3bd1b124087db');
  assert.deepEqual(verifyBuildFollowup(new Uint8Array(inputs[0]), ...args), plan);
  assert.deepEqual(calls.splice(0), ['qa']);
  inputs[9] = function () {
    assert.equal(arguments.length, 0);
    calls.push('release');
    return next;
  };
  const value = answerBuildFollowup(...inputs);
  assert.deepEqual(calls.splice(0), ['qa', 'release', 'qa']);
  assert.equal(hash(value), '5c2f7ebe6ab29fd95364438215316e0897bb749236118f1c28ed59e144acf094');
  assert.deepEqual(value, {
    format: 'premisewire/build-followup-answer/1', plan: hash(plan), grant: hash(inputs[8]),
    answer: 'before', updated: { left: 1, right: 1, shared: 1, evidence: 'same', verdict: 'same' },
  });
  assert.deepEqual(verifyBuildFollowupAnswer(packet(value), ...inputs), value);
  assert.deepEqual(calls, ['qa', 'release', 'qa']);
});

test('a separate desk may have unrelated positions and revision, or no complete answer', () => {
  const { args } = request();
  const max = Number.MAX_SAFE_INTEGER;
  for (const [positions, answer] of [
    [[max, max], 'together'], [[max, 1], 'after'], [[null, 1], null], [[2, null], null],
  ]) {
    const { plan, inputs } = followup(args, positions, 'qa', 8);
    const value = answerBuildFollowup(...inputs);
    assert.equal(value.answer, answer);
    assert.deepEqual(value.updated, answer === null ? plan.original :
      { ...plan.outcomes[answer], verdict: plan.original.verdict });
  }
});

test('one overlapping job can complete a chain but must keep its first position', () => {
  const { args } = request(3, [[1, 2, 3]], [[1], [2], [3]], [10, 20]);
  const { plan, inputs } = followup(args, [20, 30]);
  assert.equal(plan.candidates, 2);
  assert.equal(plan.additional, 1);
  assert.deepEqual(plan.question, { side: 'left', jobs: [2, 3], interval: [1, 2] });
  assert.deepEqual(plan.outcomes, {
    before: { left: 1, right: 1, shared: 1, evidence: 'same' },
    together: { left: 1, right: 1, shared: 0, evidence: 'different' },
    after: { left: 3, right: 1, shared: 0, evidence: 'different' },
  });
  assert.equal(answerBuildFollowup(...inputs).updated.evidence, 'same');
  assert.equal(answerBuildFollowup(...followup(args, [20, null]).inputs).answer, null);
  for (const p of [[21, 30], [null, 30], [null, null]]) {
    assert.throws(() => answerBuildFollowup(...followup(args, p).inputs), /Inconsistent/);
  }
  for (const scope of [['qa', 2], ['other', 1]]) {
    const { inputs } = followup(args, [20, 30], ...scope);
    let calls = 0;
    inputs[9] = () => calls++;
    assert.throws(() => answerBuildFollowup(...inputs), /same archive revision/);
    assert.equal(calls, 0);
  }
});

test('disjoint pairs in the same gap and a reversed first question retain the exact intersection', () => {
  const { args, row } = request(5, [[1, 2, 3, 4]], [[3, 4], [1, 2]]);
  assert.deepEqual(row.question.jobs, [4, 1]);
  const { plan, inputs } = followup(args, [3, 2]);
  assert.equal(plan.candidates, 7);
  assert.equal(plan.additional, 2);
  assert.deepEqual(plan.question.jobs, [2, 3]);
  assert.deepEqual(plan.outcomes, {
    before: { left: 13, right: 9, shared: 0, evidence: 'different' },
    together: { left: 5, right: 9, shared: 0, evidence: 'different' },
    after: { left: 13, right: 9, shared: 9, evidence: 'uncertain' },
  });
  assert.equal(answerBuildFollowup(...inputs).updated.evidence, 'uncertain');
});

test('publication numbers respect known capture order even in a partial record', () => {
  const { args } = request(4, [[1, 2], [], [3, 4]], [[1], [2], [3], [4]], [31, 35]);
  const { plan, inputs } = followup(args, [36, 37]);
  assert.deepEqual(plan.question, { jobs: [3, 4], side: 'left', interval: [3, 4] });
  assert.equal(answerBuildFollowup(...inputs).updated.evidence, 'same');
  for (const p of [[35, 36], [37, 32], [null, 35], [30, null]]) {
    assert.throws(() => answerBuildFollowup(...followup(args, p).inputs), /Inconsistent/);
  }
});

test('sixteen-job controls count ties exactly and rank products beyond safe integers', () => {
  const all = [Array.from({ length: 16 }, (_, i) => i + 1)];
  const mixed = request(16, all, all, [27, 27], { left_mode: 'commits' });
  const { plan, inputs } = followup(mixed.args, [27, 27]);
  assert.equal(plan.candidates, 119);
  assert.equal(plan.additional, 1);
  assert.deepEqual(plan.question, { side: 'right', jobs: [1, 3], interval: [1, 2] });
  assert.deepEqual(plan.outcomes.together, {
    left: 1, right: 10641342970443, shared: 1, evidence: 'uncertain',
  });
  assert.equal(plan.outcomes.before.right, 109820924003705);
  assert.equal(answerBuildFollowup(...inputs).updated.evidence, 'uncertain');
  const wide = planBuildFollowup(...request(16, all).args);
  assert.equal(wide.candidates, 239);
  assert.deepEqual(wide.question, { side: 'right', jobs: [1, 2], interval: [1, 2] });
  assert.equal(wide.original.right, 5315654681981355);
  assert.equal(wide.outcomes.before.shared, 2542685745501751);
  assert.equal(wide.outcomes.together.right, 230283190977853);
});

test('incomplete, settled, stale and malformed first answers cannot open a second archive', () => {
  for (const r of [request(2, [[1, 2]], undefined, [1, null]),
    request(2, [[1, 2]], [[1], [2]]), request(2, [[1, 2]], [[1], [2]], [2, 1])]) {
    assert.throws(() => planBuildFollowup(...r.args), /complete first answer/);
  }
  const { args, row } = request();
  const { inputs, plan } = followup(args, [1, 2]);
  let calls = 0;
  inputs[9] = () => calls++;
  row.first = [2, 3]; // Same relative order, different permitted record.
  assert.throws(() => answerBuildFollowup(...inputs));
  row.first = [1, 2];
  inputs[1] = packet({ ...JSON.parse(args[0]), answer: 'after' });
  assert.throws(() => answerBuildFollowup(...inputs));
  inputs[1] = args[0];
  const modified = { ...plan, additional: 0 };
  inputs[0] = packet(modified);
  inputs[8] = permission(modified, [1, 2]).grant;
  assert.throws(() => answerBuildFollowup(...inputs));
  assert.equal(calls, 0);
});

test('check both packet boundaries, independent grants, row shapes and reader types', () => {
  const { args } = request();
  const { plan, inputs, row } = followup(args, [1, 2]);
  const value = answerBuildFollowup(...inputs);
  for (const bad of [encode(plan), Buffer.alloc(4097), packet({ ...plan, candidates: 2 }),
    Buffer.concat([packet(plan), Buffer.from('\n')])]) {
    assert.throws(() => verifyBuildFollowup(bad, ...args));
  }
  for (const bad of [packet({ ...value, answer: null }), Buffer.alloc(4097), encode(value),
    Buffer.concat([packet(value), Buffer.from(' ')])]) {
    assert.throws(() => verifyBuildFollowupAnswer(bad, ...inputs));
  }
  for (const bad of [async () => row, function* () { yield row; }, new Proxy(() => row, {}),
    () => Promise.resolve(row), () => { throw new Error('unavailable'); }]) {
    assert.throws(() => answerBuildFollowup(...inputs.slice(0, 9), bad));
    assert.throws(() => planBuildFollowup(...args.slice(0, 6), bad));
  }
  for (const first of [[0, 2], [1], [1, 2, 3], [true, 1]]) {
    const { inputs } = followup(args, first);
    assert.throws(() => answerBuildFollowup(...inputs));
  }
  for (const bad of [args[5], { ...inputs[8], extra: true }, { ...inputs[8], revision: 0 }]) {
    assert.throws(() => answerBuildFollowup(...inputs.slice(0, 8), bad, () => row));
  }
  row.first = [10, 20];
  assert.throws(() => verifyBuildFollowupAnswer(packet(value), ...inputs));
});

test('detect input changes at each callback and refuse a corrected first record', () => {
  for (const [at, change] of [
    [1, inputs => inputs[8].revision++],
    [2, inputs => inputs[6].revision++],
    [3, inputs => inputs[8].revision++],
    [1, inputs => inputs[0].fill(0)],
    [2, inputs => inputs[1].fill(0)],
    [3, inputs => inputs[2].fill(0)],
    [2, inputs => inputs[3].pop()],
    [2, inputs => inputs[5].right.mode = 'commits'],
    [2, (_, row) => row.first = [3, 4]],
    [1, (_, row, data) => data.fill(0)],
  ]) {
    const { args, row } = request();
    const { inputs, row: next } = followup(args, [1, 2]);
    const data = packet(answerBuildFollowup(...inputs));
    let calls = 0;
    const read = record => () => {
      if (++calls === at) change(inputs, row, data);
      return record;
    };
    inputs[7] = read(row);
    inputs[9] = read(next);
    assert.throws(() => verifyBuildFollowupAnswer(data, ...inputs));
    assert.ok(calls >= at);
  }
});
