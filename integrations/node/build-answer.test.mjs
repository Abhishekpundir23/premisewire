import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { answerBuild, verifyBuildAnswer } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(packet(value)).digest('hex');

function checkout(attempt = 1) {
  const base = {
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40), jobs: { Unit: null, Build: null },
  };
  const sample = (build, unit) => _captureFromRows(base, {
    attempt, status: build && unit ? 'completed' : 'in_progress',
    conclusion: build && unit ? 'success' : null,
  }, [build, unit].map((passed, i) =>
    [101 + i, passed ? 'completed' : 'queued', passed ? 'success' : null]));
  const start = sample(false, false), done = sample(true, true);
  return [[start, sample(false, true), done], [start, done]];
}

const [left, right] = checkout();
const modes = { left_mode: 'commits' };
const host = pinBuild(left, right, modes);
const report = explainBuild(left, right, host);
const explanation = packet(report);

function publication(first, basis = report) {
  return {
    format: 'premisewire/build-publications/1', archive: 'qa-log', revision: 1,
    explanation: hash(basis), question: basis.question, first,
  };
}

function permission(row, basis = report) {
  return {
    format: 'premisewire/build-lookup/1', archive: 'qa-log', revision: 1,
    explanation: hash(basis), record: hash(row),
  };
}

const row = publication([101241, 101245]);
const grant = permission(row);
const request = [explanation, left, right, host, grant];
const issue = () => answerBuild(...request, () => row);

test('pin the Python checkout example and independently read once at each desk', () => {
  let calls = 0;
  function lookup() {
    assert.equal(arguments.length, 0);
    calls++;
    return structuredClone(row);
  }
  const value = answerBuild(...request, lookup);
  assert.equal(calls, 1);
  assert.deepEqual(value, {
    format: 'premisewire/build-answer/1', explanation: hash(report), grant: hash(grant),
    question: { side: 'right', jobs: [2, 1], interval: [1, 2] },
    answer: 'before', original: report.exact,
    updated: { evidence: 'same', shared: 1, left: 1, right: 1, verdict: 'same' },
  });
  assert.equal(hash(value), 'f3cdfecc7fa67f689fc8c763af453f847a8834566589812f70beaaca8f364f44');
  const bytes = new Uint8Array(packet(value));
  assert.deepEqual(verifyBuildAnswer(bytes, ...request, lookup), value);
  assert.equal(calls, 2);
  for (const text of ['Unit', 'qa-log', '101241', '101245', grant.record]) {
    assert.ok(!encode(value).includes(text));
  }
  value.question.jobs.reverse();
  assert.deepEqual(issue().question, report.question);
  assert.deepEqual(packet(report), explanation);
});

test('ties and reversals differ, missing saves preserve the original without aliasing it', () => {
  const max = Number.MAX_SAFE_INTEGER;
  for (const [first, answer] of [
    [[max, max], 'together'], [[max, max - 1], 'after'], [[1, max], 'before'],
    [[null, 7], null], [[7, null], null], [[null, null], null],
  ]) {
    const record = publication(first);
    const args = [explanation, left, right, host, permission(record), () => record];
    const value = answerBuild(...args);
    assert.equal(value.answer, answer);
    assert.deepEqual(value.updated, answer === null ? report.exact :
      { ...report.outcomes[answer], verdict: 'same' });
    assert.deepEqual(verifyBuildAnswer(packet(value), ...args), value);
    value.updated.left++;
    assert.deepEqual(value.original, report.exact);
  }
});

test('even a known order can leave uncertainty when the other desk also has a gap', () => {
  const a = [right[0], ...right], expected = pinBuild(a, right);
  const q = explainBuild(a, right, expected);
  const record = publication([8, 8], q);
  const value = answerBuild(packet(q), a, right, expected, permission(record, q), () => record);
  assert.deepEqual(value.question, { side: 'left', jobs: [1, 2], interval: [2, 3] });
  assert.deepEqual(value.updated,
    { left: 1, right: 3, shared: 1, verdict: 'same', evidence: 'uncertain' });
});

test('new attempts, a later poll and a resolved question stop the read before opening the archive', () => {
  let calls = 0;
  const read = () => { calls++; return row; };
  for (const [a, b] of [checkout(2), [[...left, left.at(-1)], right], [left, left]]) {
    const expected = pinBuild(a, b, modes);
    const newer = explainBuild(a, b, expected);
    assert.throws(() => answerBuild(explanation, a, b, expected, grant, read));
    assert.throws(() => answerBuild(packet(newer), a, b, expected, grant, read));
    if (!newer.question) {
      assert.throws(() => answerBuild(packet(newer), a, b, expected, permission(row, newer), read));
    }
  }
  assert.throws(() => answerBuild(...request, read, 'before'));
  assert.equal(calls, 0);
});

test('only an exact grant for the verified explanation allows a read', () => {
  let calls = 0;
  const read = () => { calls++; return row; };
  for (const change of [
    { revision: true }, { revision: 0 }, { revision: Number.MAX_SAFE_INTEGER + 1 },
    { format: 'premisewire/build-answer/1' }, { explanation: hash(host) }, { extra: false },
    { record: 'A'.repeat(64) }, { archive: 'a'.repeat(49) }, { archive: 'qa/log' },
    { archive: ['qa-log'] }, { archive: 'x'.repeat(4097) },
  ]) {
    assert.throws(() => answerBuild(explanation, left, right, host, { ...grant, ...change }, read));
  }
  const privateGrant = Object.defineProperty({ ...grant }, 'record', { get: read });
  assert.throws(() => answerBuild(explanation, left, right, host, privateGrant, read));
  for (const bytes of [Buffer.alloc(0), Buffer.alloc(4097), '{}', new Int8Array(3)]) {
    assert.throws(() => verifyBuildAnswer(bytes, ...request, read));
  }
  assert.equal(calls, 0);
});

test('reject incorrect archive metadata or malformed ordinals even with their own record digest', () => {
  const check = data => answerBuild(explanation, left, right, host, permission(data), () => data);
  for (const change of [
    { format: 'premisewire/build-lookup/1' }, { archive: 'wrong' }, { revision: true },
    { question: { ...row.question, jobs: [1, 2] } }, { question: { ...row.question, side: 'left' } },
    { question: { ...row.question, interval: [2, 3] } }, { explanation: hash(host) },
    { extra: 'private' }, { first: [] }, { first: [1, null, 2] }, { first: '12' },
    { first: [null, 0] }, { first: [true, 2] }, { first: ['1', 2] }, { first: [1, -2] },
  ]) assert.throws(() => check({ ...row, ...change }));
  for (const first of [[1.5, 2], [1, 2 ** 53], [1, ,], [1, undefined]]) {
    assert.throws(() => answerBuild(...request, () => publication(first)));
  }
  assert.throws(() => answerBuild(...request, () => publication([1, 2])));
});

test('revalidate the original request after the single archive callback', () => {
  for (const mutate of [
    ([bytes]) => bytes.fill(0), ([, a]) => a.push(a.at(-1)), ([, , b]) => b.reverse(),
    ([, , , c]) => c.right.mode = 'commits', ([, , , , g]) => g.revision++,
    ([, , , , g]) => g.record = hash(report),
  ]) {
    const inputs = structuredClone(request);
    assert.throws(() => answerBuild(...inputs, () => { mutate(inputs); return row; }));
  }
  const bytes = packet(issue());
  assert.throws(() => verifyBuildAnswer(bytes, ...request, () => { bytes.fill(0); return row; }));
});

test('a correct relation alone cannot validate a modified, stale or noncanonical answer', () => {
  const value = issue();
  const check = bytes => verifyBuildAnswer(bytes, ...request, () => row);
  for (const change of [
    { answer: 'after' }, { updated: report.exact }, { original: value.updated },
    { grant: hash(row) }, { explanation: hash(host) }, { question: null }, { first: row.first },
  ]) assert.throws(() => check(packet({ ...value, ...change })));
  assert.throws(() => check(Buffer.from(encode(value) + '\n')));
  assert.throws(() => check(Buffer.from('{"answer":"before",' + encode(value).slice(1))));
  const next = publication([7, 8]);
  assert.throws(() => verifyBuildAnswer(packet(value), explanation, left, right, host,
    permission(next), () => next));
});

test('read only plain data, reject asynchronous readers and keep archive errors private', () => {
  let calls = 0;
  function forbidden() { calls++; throw new Error('private path'); }
  const record = Object.defineProperty({ ...row }, 'first', { get: forbidden });
  for (const lookup of [
    async () => forbidden(), function* () { forbidden(); }, () => record,
    () => new Proxy(row, { ownKeys: forbidden }), () => ({ ...row, extra: 'a'.repeat(4097) }),
  ]) assert.throws(() => answerBuild(...request, lookup));
  assert.equal(calls, 0);
  assert.throws(() => answerBuild(...request, forbidden), /^Error: Could not read the build archive$/);
  assert.equal(calls, 1);
});
