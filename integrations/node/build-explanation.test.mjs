import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { explainBuild, verifyBuildExplanation } from './build-explanation.mjs';
import { pinBuild, reviewBuild, verifyBuildReview } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = obj => Buffer.from(encode(obj));
const digest = obj => createHash('sha256').update(packet(obj)).digest('hex');
const base = {
  format: 'premisewire/github-checks/1', repository: 'example/checkout',
  workflow_id: 7, run_id: 42, sha: 'a'.repeat(40),
};

function sample(results, names = results.map((_, i) => 'Test ' + String(i + 1).padStart(2, '0'))) {
  const jobs = Object.fromEntries(names.toReversed().map(name => [name, null]));
  const complete = results.every(Boolean);
  const failed = results.some(c => c === 'failure' || c === 'timed_out');
  return _captureFromRows({ ...base, jobs }, {
    attempt: 1, status: complete ? 'completed' : 'in_progress',
    conclusion: complete ? (failed ? 'failure' : 'success') : null,
  }, results.map((c, i) => [101 + i, c ? 'completed' : 'queued', c]));
}

function history(width, ...groups) {
  const rows = Array(width).fill(null);
  return [[], ...groups].map(group => {
    for (const n of group) rows[n - 1] = 'success';
    return sample(rows);
  });
}

function check(a, b, modes = {}) {
  const expected = pinBuild(a, b, modes);
  const value = explainBuild(a, b, expected);
  const review = reviewBuild(a, b, expected);
  assert.equal(value.context, review.context);
  assert.deepEqual(value.exact, review.exact);
  assert.deepEqual(verifyBuildExplanation(new Uint8Array(packet(value)), a, b, expected), value);
  if (value.question) {
    const side = value.question.side, other = side === 'left' ? 'right' : 'left';
    const rows = Object.values(value.outcomes);
    assert.equal(rows.length, 3);
    for (const key of [side, 'shared']) {
      assert.equal(rows.reduce((n, row) => n + row[key], 0), review.exact[key]);
    }
    for (const row of rows) assert.equal(row[other], review.exact[other]);
  }
  return value;
}

const names = ['Build', 'Unit'];
const start = sample([null, null], names);
const unit = sample([null, 'success'], names);
const done = sample(['success', 'success'], names);
const left = [start, unit, done], right = [start, done];
const atomic = { left_mode: 'commits' };
const host = pinBuild(left, right, atomic);

test('the checkout example names the actual interval and keeps all answers hypothetical', () => {
  const value = check(left, right, atomic);
  assert.deepEqual(value, {
    format: 'premisewire/build-explanation/1',
    context: 'c82107eb576b7980469cd470dd011be4e8fd5b34d328d0cf585196cbc0f1c0a2',
    exact: { left: 1, right: 3, shared: 1, evidence: 'uncertain', verdict: 'same' },
    reason: null,
    question: { side: 'right', jobs: [2, 1], interval: [1, 2] },
    examples: { matching: [[2], [1]], alternative: [[1, 2]] },
    outcomes: {
      before: { left: 1, right: 1, shared: 1, evidence: 'same' },
      together: { left: 1, right: 1, shared: 0, evidence: 'different' },
      after: { left: 1, right: 1, shared: 0, evidence: 'different' },
    },
  });
  assert.equal(digest(value), '91a7c81a8a687a4d738f0772a61bb7de669df322f6b0eb6dcf6a5f3b767a5a28');
  for (const text of [...names, base.repository, base.sha, start.fingerprint, unit.fingerprint]) {
    assert.ok(!encode(value).includes(text));
  }
});

test('a recorded tie and the opposite order each supply a different conflict', () => {
  const crossed = [start, sample(['success', null], names), done];
  const tie = check(left, right, { right_mode: 'commits' });
  assert.deepEqual(tie.reason, { kind: 'tie', jobs: [1, 2], left: [3, 2], right: [2, 2] });
  const order = check(left, crossed);
  assert.deepEqual(order.reason, { kind: 'order', jobs: [1, 2], left: [3, 2], right: [2, 3] });
  for (const value of [tie, order]) {
    assert.equal(value.exact.evidence, 'different');
    assert.equal(value.question, null);
    assert.equal(value.examples, null);
    assert.equal(value.outcomes, null);
  }
});

test('prefer a missing decisive result over a known order conflict, in job position order', () => {
  const a = history(5, [1], [2], [], [4, 5]);
  const b = history(5, [2], [1], [3]);
  const report = check(a, b);
  assert.deepEqual(report.reason, { kind: 'missing', jobs: [3], left: [null], right: [4] });
  assert.deepEqual(check(b, a).reason, { kind: 'missing', jobs: [3], left: [4], right: [null] });
  assert.equal(report.exact.verdict, 'same');
  assert.equal(report.exact.evidence, 'different');
});

test('same evidence gives no question even for skipped and neutral jobs', () => {
  const a = [sample([null, null]), sample(['skipped', 'neutral'])];
  for (const value of [check(a, [a[0], a[0]]), check(left, left), check(right, right,
    { left_mode: 'commits', right_mode: 'commits' })]) {
    assert.equal(value.exact.evidence, 'same');
    for (const key of ['reason', 'question', 'outcomes', 'examples']) assert.equal(value[key], null);
  }
});

test('a timeout and failure both count, ignoring jobs with no decisive capture', () => {
  const a = [
    sample([null, null, null]),
    sample(['skipped', null, 'timed_out']),
    sample(['skipped', 'failure', 'timed_out']),
  ];
  const b = [a[0], a[0], a[0], a[2], a[2]];
  const r = check(b, a);
  assert.deepEqual(r.question, { side: 'left', jobs: [3, 2], interval: [3, 4] });
  assert.deepEqual(r.examples, { matching: [[3], [2]], alternative: [[2, 3]] });
  assert.deepEqual(r.outcomes.before, { left: 1, right: 1, shared: 1, evidence: 'same' });
});

test('prefer an adjacent known relation over an earlier pair with two unknown orders', () => {
  const a = history(5, [1, 3], [2, 4], [5]), b = history(5, [], [1, 2, 3, 4], [5]);
  const r = check(a, b);
  assert.deepEqual(r.question, { side: 'right', jobs: [3, 2], interval: [2, 3] });
  assert.deepEqual(r.examples, {
    matching: [[1, 3], [2, 4], [5]], alternative: [[1, 2, 3, 4], [5]],
  });
  assert.deepEqual(r.outcomes, {
    before: { left: 9, right: 31, shared: 9, evidence: 'uncertain' },
    together: { left: 9, right: 13, shared: 0, evidence: 'different' },
    after: { left: 9, right: 31, shared: 0, evidence: 'different' },
  });
});

test('an independently recorded tie controls which branch can still match', () => {
  const a = history(4, [3, 4], [1, 2]), b = history(4, [1, 2, 3, 4]);
  const r = check(a, b, atomic);
  assert.deepEqual(r.question, { side: 'right', jobs: [3, 4], interval: [1, 2] });
  assert.deepEqual(r.examples, { matching: [[3, 4], [1, 2]], alternative: [[3], [4], [1, 2]] });
  assert.deepEqual(r.outcomes.together, { left: 1, right: 13, shared: 1, evidence: 'uncertain' });
  assert.equal(r.outcomes.before.shared, 0);
  assert.equal(r.outcomes.after.shared, 0);
});

test('if both snapshots leave the same gap, preserve every branch and other batch factors', () => {
  const a = history(6, [1], [2, 3, 4], [5, 6]);
  const r = check(a, a);
  assert.deepEqual(r.question, { side: 'left', jobs: [2, 3], interval: [2, 3] });
  assert.deepEqual(r.examples, {
    matching: [[1], [2, 3, 4], [5, 6]], alternative: [[1], [2], [3, 4], [5, 6]],
  });
  assert.deepEqual(r.outcomes.before, { left: 15, right: 39, shared: 15, evidence: 'uncertain' });
  assert.deepEqual(r.outcomes.together, { left: 9, right: 39, shared: 9, evidence: 'uncertain' });
  assert.deepEqual(r.outcomes.after, r.outcomes.before);
});

test('use exact integers through the maximum interval and the full 16-job batch', () => {
  const jobs = Array.from({ length: 16 }, (_, i) => i + 1);
  const [empty, full] = history(16, jobs);
  const a = [...Array(255).fill(empty), full];
  const r = check(a, [empty, full]);
  assert.deepEqual(r.question, { side: 'left', jobs: [1, 2], interval: [255, 256] });
  assert.deepEqual(r.examples, { matching: [jobs], alternative: [[1], jobs.slice(1)] });
  assert.equal(r.outcomes.together.shared, 230283190977853);
  assert.equal(r.outcomes.before.shared, 2542685745501751);
  assert.equal(r.outcomes.before.right, 5315654681981355);
});

test('job indices are numeric after scalar sorting, including 10 and prototype names', () => {
  const keys = ['10', '2', '__proto__', 'constructor', 'toString', 'z', 'é', 'β', '♢', '𐀀', '🚲'];
  const state = ids => sample(keys.map((_, i) => ids.includes(i + 1) ? 'success' : null), keys);
  const a = [state([]), state([10]), state([2, 10, 11])], b = [a[0], a.at(-1)];
  const r = check(a, b);
  assert.deepEqual(r.question.jobs, [10, 2]);
  assert.deepEqual(r.examples, { matching: [[10], [2, 11]], alternative: [[2, 10, 11]] });
  const c = [a[0], state([2, 11]), a.at(-1)];
  assert.deepEqual(check(a, c).reason, { kind: 'order', jobs: [2, 10], left: [3, 2], right: [2, 3] });
  for (const key of keys.slice(2)) assert.ok(!encode(r).includes(key));
});

test('bind both modes, duplicate observations and the entire canonical explanation', () => {
  const value = explainBuild(left, right, host), wire = packet(value);
  const verify = data => verifyBuildExplanation(data, left, right, host);
  for (const mutate of [
    r => r.question.jobs.reverse(), r => r.question.side = 'left',
    r => r.question.interval[1]++, r => r.examples.matching.reverse(),
    r => r.examples.alternative[0].reverse(), r => r.outcomes.before.shared++,
    r => r.outcomes.after.evidence = 'same', r => r.exact.left++,
    r => r.reason = {}, r => r.context = '0'.repeat(64), r => r.answer = 'before',
  ]) {
    const altered = structuredClone(value);
    mutate(altered);
    assert.throws(() => verify(packet(altered)));
  }
  const review = packet(reviewBuild(left, right, host));
  for (const data of [review, wire.toString(), new Int8Array(wire), wire.subarray(1),
    Buffer.concat([wire, Buffer.from('\n')]), Buffer.alloc(1024 * 1024 + 1),
    Buffer.from('{"reason":null,' + encode(value).slice(1))]) assert.throws(() => verify(data));
  assert.throws(() => verifyBuildReview(wire, left, right, host));
  assert.throws(() => verifyBuildExplanation(wire, left, right, pinBuild(left, right)));
  assert.throws(() => explainBuild([start, ...left], right, host));
  assert.throws(() => explainBuild(left, right, { ...host, attempt: true }));
  assert.throws(() => explainBuild(left, right, host, 'before'));
  assert.throws(() => verifyBuildExplanation(wire, left, right, host, true));
  const altered = verify(wire);
  altered.examples.matching[0].pop();
  assert.deepEqual(verify(wire), value);
});

test('verify private copies without invoking accessor or proxy hooks', () => {
  const wire = packet(explainBuild(left, right, host));
  let calls = 0;
  function forbidden() { calls++; throw new Error('unexpected callback'); }
  const rows = structuredClone(left);
  Object.defineProperty(rows[1].jobs.Unit, 'state', { get: forbidden });
  const ctx = structuredClone(host);
  Object.defineProperty(ctx.right, 'mode', { get: forbidden });
  assert.throws(() => verifyBuildExplanation(wire, rows, right, host));
  assert.throws(() => verifyBuildExplanation(wire, left, right, ctx));
  assert.throws(() => explainBuild(left, new Proxy(right, { ownKeys: forbidden }), host));
  const bytes = Buffer.alloc(1024 * 1024 + 1);
  Object.defineProperty(bytes, 'byteLength', { get: forbidden });
  assert.throws(() => verifyBuildExplanation(bytes, left, right, host), /1 MiB/);
  assert.equal(calls, 0);
});
