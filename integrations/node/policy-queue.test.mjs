import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { _captureFromRows, encodeChallenge } from './challenge.mjs';
import { decideQueue, offerQueue, verifyQueue } from './interval-policy.mjs';
import { buildRunFeed } from './observer.mjs';

// Recreate the opening in experiments.interval.corpus.cases()[0] without
// Python. The expected stamp below was produced by Python's offer_queue.
const sample = _captureFromRows({
  format: 'premisewire/github-checks/1', repository: 'example/paintbox',
  workflow_id: 84044, run_id: 7400200, sha: 'f7d03acf7cc17c67645c6317fc556a9113df2858',
  jobs: { Build: null, Unit: null },
}, { attempt: 1, status: 'completed', conclusion: 'success' },
[[7400200010, 'completed', 'success'], [7400200011, 'completed', 'success']]);
const caseId = 'run-7400200';
const feed = buildRunFeed({ caseId, samples: [sample] });
const header = `wire 1 queue
source observer interval.checked checks.pass checks.steady citation.matches
`;
const first = Buffer.from(header + `rule yes verdict <- checks.pass
rule no !verdict <- interval.checked
rule retry review <- verdict
rule skip !review <- !verdict
`);
const second = Buffer.from(header + `rule skip !review <- clear
rule clean clear <- checks.steady & citation.matches
`);
const pin = bytes => createHash('sha256').update(bytes).digest('hex');
const a = pin(first), b = pin(second);
const policies = new Map([[a, first], [b, second]]);
const host = {
  case: caseId, expected: feed.digest, grant: 'both', reviewer: 'release-desk', epoch: 7,
  opening: { case: caseId, revision: 1, digest: feed.digest, fingerprint: sample.fingerprint },
  questions: [{ policy: a, goal: 'verdict' }, { policy: b, goal: 'review' },
    { policy: a, goal: 'review' }, { policy: b, goal: 'clear' }],
};
const stamp = Buffer.from('721312213cb7143579df641d2fb0b88d330b60313630b5327ba48f0fc846503a', 'hex');
const checked = {
  action: 'checked', case: caseId, digest: feed.digest, offset: 1, revision: 1,
  current: 'yes', continuous: 'yes', citation: 'yes', reviewer: 'release-desk', epoch: 7,
  answers: [
    { policy: a, goal: 'verdict', status: 'conflict', fired: ['no', 'yes'] },
    { policy: b, goal: 'review', status: 'refuted', fired: ['clean', 'skip'] },
    { policy: a, goal: 'review', status: 'unknown', fired: ['no', 'yes'] },
    { policy: b, goal: 'clear', status: 'supported', fired: ['clean', 'skip'] },
  ],
};
const denied = { action: 'deny' };
const unexpected = () => assert.fail('unexpected read');
const schedule = ['auth', 'feed', 'auth', a, 'auth', b, 'auth', 'auth'];

function run(operation, read, expected) {
  const log = [];
  let calls = 0;
  const result = operation(
    () => { log.push('auth'); return read(++calls); },
    () => { log.push('feed'); return Buffer.from(encodeChallenge(feed) + '\n'); },
    digest => { log.push(digest); return new Uint8Array(policies.get(digest)); },
  );
  assert.deepEqual(log, expected);
  return result;
}

test('interleaved goals share one read per digest within each fresh operation', () => {
  const read = () => structuredClone(host);
  const decision = run(decideQueue, read, schedule);
  assert.deepEqual(decision, checked);
  decision.answers[0].fired.pop();
  assert.deepEqual(decision.answers[2].fired, ['no', 'yes']);
  assert.deepEqual(run(offerQueue, read, schedule), stamp);
  const verify = verifyQueue.bind(null, new Uint8Array(stamp));
  assert.deepEqual(run(verify, read, schedule), checked);
});

test('withdrawal stops at every boundary, withholding even a mismatch', () => {
  for (const grant of ['none', 'status', 'receipt']) {
    for (const [stop, count] of [[1, 1], [2, 3], [3, 5], [4, 7], [5, 8]]) {
      const read = step => step === stop ? { grant, get opening() { return unexpected(); },
        get questions() { return unexpected(); } } : host;
      const expected = schedule.slice(0, count);
      assert.deepEqual(run(decideQueue, read, expected), denied);
      assert.equal(run(offerQueue, read, expected), null);
      for (const proposal of [stamp, null, Buffer.alloc(32)]) {
        assert.deepEqual(run(verifyQueue.bind(null, proposal), read, expected), denied);
      }
    }
  }
});

test('host mutations during reads invalidate the whole operation before another policy', () => {
  const other = '0'.repeat(64);
  for (const mutate of [
    h => { h.epoch++; }, h => { h.reviewer = 'replacement'; },
    h => { h.expected = other; }, h => { h.case = h.opening.case = 'other'; },
    h => { h.opening.digest = other; }, h => { h.opening.fingerprint = other; },
    h => { h.opening.revision++; }, h => { h.questions.reverse(); },
    h => { h.questions[0].goal = 'later'; }, h => { h.questions[1].policy = other; },
    h => { h.questions.pop(); },
  ]) {
    const h = structuredClone(host);
    assert.deepEqual(decideQueue(() => h, () => { mutate(h); return feed; }, unexpected), denied);
    const live = structuredClone(host);
    assert.equal(offerQueue(() => live, () => feed, digest => {
      assert.equal(digest, a);
      mutate(live);
      return first;
    }), null);
    const late = structuredClone(host);
    const read = step => { if (step === 5) mutate(late); return late; };
    assert.deepEqual(run(verifyQueue.bind(null, stamp), read, schedule), denied);
  }
});

test('verification rejects stale authority, reordered questions and altered bytes', () => {
  const load = key => policies.get(key);
  for (const h of [{ ...host, reviewer: 'replacement' }, { ...host, epoch: 8 },
    { ...host, questions: host.questions.toReversed() },
    { ...host, questions: host.questions.slice(1) }]) {
    assert.throws(() => verifyQueue(stamp, () => h, () => feed, load), /queue delivery differs/);
  }
  const later = buildRunFeed({ caseId, samples: [sample, null] });
  assert.throws(() => verifyQueue(stamp, () => ({ ...host, expected: later.digest }),
    () => later, load), /queue delivery differs/);
  const next = Buffer.from(first.toString().replace('wire 1 queue', 'wire 1 next'));
  const questions = host.questions.map(q => q.policy === a ? { ...q, policy: pin(next) } : q);
  assert.throws(() => verifyQueue(stamp, () => ({ ...host, questions }), () => feed,
    digest => digest === a ? first : digest === b ? second : next), /queue delivery differs/);
  const changed = Buffer.from(stamp);
  changed[31] ^= 1;
  for (const proposal of [changed, null, stamp.toString('hex'), [...stamp], stamp.subarray(1),
    Buffer.concat([stamp, Buffer.of(0)]), new Uint16Array(stamp), Object.create(Uint8Array.prototype)]) {
    assert.throws(() => verifyQueue(proposal, () => host, () => feed, load), /queue delivery differs/);
  }
});

test('strict queue shape, grants, bounds and unsigned goals are checked before any load', () => {
  const q = host.questions[0], head = host.opening;
  const fail = override => {
    let reads = 0;
    assert.throws(() => decideQueue(() => ({ ...host, ...override }), () => { reads++; }, unexpected));
    assert.equal(reads, 0);
  };
  for (const patch of [
    { grant: 'other' }, { grant: ['both'] }, { extra: true }, { [Symbol()]: 'unexpected' },
    { case: 'a.b' }, { reviewer: 'x'.repeat(49) }, { reviewer: ['desk'] }, { reviewer: 'Desk' },
    { expected: feed.digest.toUpperCase() }, { expected: [feed.digest] },
    { opening: { ...head, case: 'other' } }, { opening: { ...head, extra: null } },
    { opening: { ...head, digest: 'invalid' } }, { opening: { ...head, fingerprint: null } },
  ]) fail(patch);
  for (const n of [0, -1, 0.5, true, '1', 2 ** 53, NaN, Infinity]) {
    fail({ epoch: n });
    fail({ opening: { ...head, revision: n } });
  }
  const accessor = Object.defineProperty({ ...q }, 'goal', { get: unexpected });
  const rows = Object.defineProperty([q], 0, { get: unexpected });
  class Extended extends Array {}
  for (const questions of [
    [], null, { 0: q, length: 1 }, [q, q], [q, , q], rows, Object.assign([q], { extra: 1 }),
    new Extended(q), [new Proxy(q, { get: unexpected })],
    [accessor], [Object.create(q)], [{ ...q, extra: true }], [{ ...q, policy: [a] }],
    [{ ...q, policy: a.slice(1) }], [{ ...q, goal: ['verdict'] }],
    ...['', '!verdict', 'a..b', 'Á', 'verdict\n', 'a'.repeat(65)].map(goal => [{ ...q, goal }]),
    Array.from({ length: 33 }, (_, i) => ({ ...q, goal: 'g' + i })),
    Array.from({ length: 9 }, (_, i) => ({ ...q, policy: pin(String(i)) })),
  ]) fail({ questions });
  assert.throws(() => decideQueue(() => Object.create(host), unexpected, unexpected), /queue grant/);
  assert.throws(() => decideQueue(() => Object.defineProperty({ ...host }, 'opening',
    { get: unexpected }), unexpected, unexpected), /queue authority/);
});

test('up to eight independent policies and 32 questions, including maximum scalar sizes', () => {
  const goals = ['a'.repeat(64), 'a.b', 'a.c', 'constructor'];
  const rules = goals.map((g, i) => 'rule r' + i + ' ' + g + ' <- interval.checked\n').join('');
  const programs = new Map();
  for (let i = 0; i < 8; i++) {
    const bytes = Buffer.from(header.replace('queue', 'queue.' + i) + rules);
    programs.set(pin(bytes), bytes);
  }
  const questions = [...programs.keys()].flatMap(policy => goals.map(goal => ({ policy, goal })));
  const h = { ...host, questions, epoch: Number.MAX_SAFE_INTEGER, reviewer: 'x'.repeat(48) };
  let checks = 0;
  const result = decideQueue(() => { checks++; return h; }, () => feed, key => programs.get(key));
  assert.equal(checks, 11);
  assert.equal(result.answers.length, 32);
  assert.ok(result.answers.every(answer => answer.status === 'supported'));
});

test('an invalid feed, later policy or reused goal never yields partial decisions', () => {
  assert.throws(() => decideQueue(() => host, () => ({ ...feed, samples: [] }), unexpected),
    /run samples/);
  assert.throws(() => offerQueue(() => host, () => feed, () => first), /policy digest differs/);
  const cyclic = Buffer.from(second + 'rule unused dead <- dead\n');
  const questions = [{ policy: a, goal: 'review' }, { policy: pin(cyclic), goal: 'clear' }];
  assert.throws(() => decideQueue(() => ({ ...host, questions }), () => feed,
    key => key === a ? first : cyclic), /Cyclic/);
  for (const goal of ['checks.pass', 'absent']) {
    const invalid = [host.questions[0], { policy: a, goal }];
    assert.throws(() => offerQueue(() => ({ ...host, questions: invalid }), () => feed,
      () => first), /derived/);
  }
});
