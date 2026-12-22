import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { pinBuild, reviewBuild, verifyBuildReview } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const digest = value => createHash('sha256').update(packet(value)).digest('hex');
const base = {
  format: 'premisewire/github-checks/1', repository: 'example/checkout',
  workflow_id: 7, run_id: 42, sha: 'a'.repeat(40), jobs: { Unit: null, Build: null },
};
const job = (id, conclusion) => [id, conclusion ? 'completed' : 'queued', conclusion ?? null];
const sample = (rows, source = base, run = {}) => _captureFromRows(source, {
  attempt: 1, status: 'in_progress', conclusion: null, ...run,
}, rows);
const complete = { status: 'completed', conclusion: 'success' };
const start = sample([job(101), job(102)]);
const unit = sample([job(101), job(102, 'success')]);
const pass = [job(101, 'success'), job(102, 'success')];
const done = sample(pass, base, complete);
const left = [start, unit, done], right = [start, done];
const opts = { left_mode: 'commits' };
const host = pinBuild(left, right, opts);

function check(a, b, modes = {}) {
  const expected = pinBuild(a, b, modes);
  const value = reviewBuild(a, b, expected);
  const wire = packet(value);
  assert.deepEqual(verifyBuildReview(new Uint8Array(wire), a, b, expected), value);
  return value;
}

test('both readers reproduce the pinned checkout example from raw captures', () => {
  // Python examples.build_review_demo with the left atomic and the right sampled.
  const r = check(left, right, opts);
  assert.equal(r.context, 'c82107eb576b7980469cd470dd011be4e8fd5b34d328d0cf585196cbc0f1c0a2');
  assert.equal(digest(r), 'b52f199784ee85d9eb52863ce00527ef7bf686779d3b8959bee350ccaad72309');
  assert.deepEqual(r.left.publications, [2, 3]);
  assert.deepEqual(r.right.publications, [2]);
  assert.deepEqual(r.analysis.schedules, { left: 1, right: 3 });
  assert.deepEqual(r.changed, []);
  assert.equal(r.analysis.observed.verdict.result, 'uncertain');
  assert.equal(r.analysis.verdict.result, 'same');
  assert.equal(r.analysis.evidence.result, 'uncertain');
  assert.deepEqual(r.exact, { verdict: 'same', evidence: 'uncertain', left: 1, right: 3, shared: 1 });
  for (const field of ['Unit', 'example/checkout', start.fingerprint, done.sha]) {
    assert.ok(!encode(r).includes(field));
  }
  const atomic = check(left, right, { ...opts, right_mode: 'commits' });
  assert.equal(atomic.analysis.evidence.result, 'different');
  assert.throws(() => verifyBuildReview(packet(atomic), left, right, host));
});

test('keep repeated polls and invisible phase changes in the pin, skip them as publications', () => {
  const waiting = sample([[101, 'waiting', null], job(102)]);
  const a = [start, start, waiting, unit, unit, done, done];
  const b = [start, waiting, start, unit, done];
  const ctx = pinBuild(a, b);
  assert.equal(ctx.left.fingerprints.length, 7);
  assert.deepEqual(ctx.left.fingerprints, a.map(s => s.fingerprint));
  const r = check(a, b);
  assert.deepEqual(r.left.publications, [4, 6]);
  assert.deepEqual(r.right.publications, [4, 5]);
  assert.deepEqual(r.analysis.observed.left.gaps, [1, 2]);
  assert.equal(r.analysis.evidence.result, 'same');
  assert.throws(() => reviewBuild(a.slice(1), b, ctx));
  assert.throws(() => reviewBuild(a, [waiting, start, start, unit, done], ctx));
  assert.throws(() => reviewBuild(b, a, ctx));
});

test('simultaneous progress is unnecessary and the two closing views have no assumed order', () => {
  const a = sample([job(101, 'failure'), job(102)]);
  const b = sample([job(101), job(102, 'timed_out')]);
  const r = check([start, a], [start, b]);
  assert.deepEqual(r.changed, [1, 2]);
  assert.deepEqual(r.left.blockers, [1]);
  assert.deepEqual(r.left.unresolved, [2]);
  assert.deepEqual(r.right.blockers, [2]);
  assert.deepEqual(r.right.unresolved, [1]);
  assert.equal(r.analysis.verdict.result, 'same');
  assert.equal(r.analysis.evidence.result, 'different');
  assert.deepEqual(r.exact, { verdict: 'same', evidence: 'different', left: 1, right: 1, shared: 0 });
  assert.equal(check(left, [start, start]).analysis.verdict.result, 'different');
});

function builds(width, ...groups) {
  const ids = Array.from({ length: width }, (_, i) => i + 1);
  const source = { ...base, jobs: Object.fromEntries(ids.map(i => ['job' + i, null])) };
  const completed = new Set();
  return [[], ...groups].map(group => {
    for (const id of group) completed.add(id);
    return sample(ids.map(i => job(i, completed.has(i) ? 'success' : null)), source);
  });
}

test('exact counts remain safe at sixteen simultaneous outcomes', () => {
  const all = Array.from({ length: 16 }, (_, i) => i + 1);
  const series = builds(16, all);
  const r = check(series, series);
  const count = 5315654681981355;
  assert.equal(r.analysis.verdict.result, 'uncertain');
  assert.equal(r.analysis.schedules.left, null);
  assert.deepEqual(r.exact,
    { verdict: 'same', evidence: 'uncertain', left: count, right: count, shared: count });
  const split = builds(16, all.slice(0, 8), all.slice(8));
  assert.deepEqual(check(split, series).exact,
    { verdict: 'same', evidence: 'uncertain', left: 545835 ** 2, right: count, shared: 545835 ** 2 });
  assert.equal(check(split, series, opts).exact.shared, 1);
  assert.equal(check(split, series, { right_mode: 'commits' }).exact.shared, 0);
});

test('intersect overlapping publication groups and refuse crossed ordering or split commits', () => {
  const a = builds(6, [1, 2], [3, 4, 5, 6]);
  const b = builds(6, [1, 2, 3, 4], [5, 6]);
  const crossed = builds(6, [1, 3], [2, 4, 5, 6]);
  const fine = builds(6, [1, 2], [3, 4], [5, 6]);
  assert.deepEqual(check(a, b).exact,
    { verdict: 'same', evidence: 'uncertain', left: 225, right: 225, shared: 27 });
  assert.deepEqual(check(a, crossed).exact,
    { verdict: 'same', evidence: 'different', left: 225, right: 225, shared: 0 });
  assert.equal(check(a, b, opts).exact.shared, 0);
  assert.equal(check(b, a, opts).exact.shared, 0);
  assert.equal(check(fine, a, opts).exact.shared, 1);
  assert.equal(check(fine, b, opts).exact.shared, 1);
  assert.equal(check(a, fine, { ...opts, right_mode: 'commits' }).exact.shared, 0);
  assert.equal(check(fine, fine, { ...opts, right_mode: 'commits' }).exact.evidence, 'same');
});

test('an abstention and a status change are visible without inventing evidence', () => {
  const a = sample([job(101, 'skipped'), job(102, 'cancelled')]);
  const b = sample([job(101), [102, 'in_progress', null]]);
  const r = check([a, a], [start, b]);
  assert.deepEqual(r.changed, [1, 2]);
  assert.deepEqual(r.left.unresolved, [1, 2]);
  assert.deepEqual(r.right.unresolved, [1, 2]);
  assert.deepEqual(r.left.publications, []);
  assert.deepEqual(r.right.publications, []);
  assert.equal(r.analysis.observed.left.after, 'unknown');
  assert.equal(r.analysis.evidence.result, 'same');
});

test('scalar ordering of numeric, Unicode and prototype names applies even across job 10', () => {
  const names = ['10', '2', '__proto__', 'constructor', 'toString', 'z', 'é', 'β', '♢', '𐀀', '🚲'];
  const source = { ...base, jobs: Object.fromEntries(names.toReversed().map(k => [k, null])) };
  const a = sample(names.map((_, i) => job(i + 1)), source);
  const b = sample(names.map((_, i) => job(i + 1, i === 9 ? 'failure' : 'success')), source);
  const series = [a, b], partial = [a, a];
  assert.deepEqual(pinBuild(series, partial).required, names);
  const r = check(series, partial);
  assert.deepEqual(r.left.blockers, [10]);
  assert.deepEqual(r.changed, names.map((_, i) => i + 1));
  assert.deepEqual(r.analysis.schedules, { left: null, right: 1 });
  assert.equal(r.analysis.verdict.result, 'different');
  const limited = check(series, series);
  assert.equal(limited.analysis.verdict.result, 'uncertain');
  assert.equal(limited.analysis.verdict.shared, null);
  assert.equal(check(series, series, { ...opts, right_mode: 'commits' }).analysis.verdict.result,
    'same');
});

test('reject mixed attempts, changed identity, missing jobs and impossible terminal results', () => {
  const rerun = sample([job(201), job(202)], base, { attempt: 2 });
  const swapped = sample([job(102), job(101)]);
  const missing = sample([[null, 'missing', null], job(102)]);
  const one = sample([job(101)], { ...base, jobs: { Build: null } });
  const other = sample([job(101), job(102)], { ...base, run_id: 43 });
  for (const row of [rerun, swapped, missing, one, other]) {
    assert.throws(() => pinBuild([start, row], right));
    assert.throws(() => pinBuild(left, [row, row]));
  }
  const failed = sample([job(101, 'failure'), job(102)]);
  const timed = sample([job(101, 'timed_out'), job(102)]);
  assert.throws(() => pinBuild([start, timed], [start, failed]));
  const otherRun = sample(pass, base, { ...complete, conclusion: 'failure' });
  assert.throws(() => pinBuild(left, [start, otherRun]));
  assert.throws(() => pinBuild([unit, done], right));
  assert.throws(() => pinBuild([start, unit, start], right));
  assert.throws(() => pinBuild([start, done, sample(pass)], right));
  assert.throws(() => pinBuild([start, sample([[101, 'in_progress', null], job(102)]), start], right));
});

test('check all derived fields and every ordered context position independently', () => {
  for (const change of [
    c => c.jobs.Unit.state = 'unknown', c => c.receipt.facts = {}, c => c.snapshot = '0'.repeat(64),
    c => c.jobs.Unit.id = 101, c => c.status = 'supported', c => c.extra = true,
  ]) {
    const fake = structuredClone(unit);
    change(fake);
    delete fake.fingerprint;
    fake.fingerprint = digest(fake);
    assert.throws(() => pinBuild([start, fake], right));
  }
  for (const change of [
    c => c.attempt = true, c => c.workflow_id++, c => c.sha = 'b'.repeat(40),
    c => c.required.reverse(), c => c.left.mode = 'unknown', c => c.format += '0',
    c => c.right.fingerprints.pop(), c => c.left.extra = true, c => c.extra = 0,
  ]) {
    const fake = structuredClone(host);
    change(fake);
    assert.throws(() => reviewBuild(left, right, fake));
  }
});

test('enforce list and mode limits before trusting either history', () => {
  const limit = Array(256).fill(start);
  assert.equal(pinBuild(limit, limit).left.fingerprints.length, 256);
  for (const invalid of [null, [start], [start, null, done], [...limit, start], [start, , done],
    Object.assign([...left], { other: 1 }), [start, { ...unit, jobs: [] }]]) {
    assert.throws(() => pinBuild(invalid, right));
  }
  for (const options of [true, [], null, { left_mode: 'commit' }, { right_mode: null },
    { left: 'commits' }, { [Symbol()]: 1 }, { left_mode: undefined }]) {
    assert.throws(() => pinBuild(left, right, options));
  }
  assert.throws(() => pinBuild(left, right, opts, false));
  assert.throws(() => reviewBuild(left, right, host, true));
  assert.throws(() => reviewBuild(left, right));
});

test('malformed properties cannot run getters while verifying the host or its histories', () => {
  let calls = 0;
  const forbidden = () => { calls++; throw new Error('unexpected callback'); };
  const ctx = structuredClone(host);
  Object.defineProperty(ctx.left, 'mode', { get: forbidden });
  assert.throws(() => reviewBuild(left, right, ctx));
  const rows = structuredClone(left);
  Object.defineProperty(rows[1].jobs.Unit, 'id', { get: forbidden });
  assert.throws(() => pinBuild(rows, right));
  assert.throws(() => pinBuild(new Proxy(left, { ownKeys: forbidden }), right));
  assert.equal(calls, 0);
});

test('only complete exact bytes verify and returned values are private', () => {
  const r = reviewBuild(left, right, host), bytes = packet(r);
  const copy = verifyBuildReview(bytes, left, right, host);
  copy.left.publications.length = 0;
  copy.analysis.observed.left.steps = 0;
  assert.deepEqual(verifyBuildReview(bytes, left, right, host), r);
  for (const bad of [encode(r), null, new Int8Array(bytes), bytes.subarray(1),
    Buffer.alloc(1024 * 1024 + 1), Buffer.concat([bytes, Buffer.from('\n')]),
    Buffer.from('{"changed":[],' + encode(r).slice(1)), packet(copy),
    packet({ ...r, changed: [1] }), packet({ ...r, context: '0'.repeat(64) }),
    packet({ ...r, exact: { ...r.exact, shared: 0 } }),
    packet({ ...r, analysis: { ...r.analysis, evidence: { result: 'same' } } })]) {
    assert.throws(() => verifyBuildReview(bad, left, right, host));
  }
  assert.throws(() => verifyBuildReview(bytes, left, right, host, opts));
});
