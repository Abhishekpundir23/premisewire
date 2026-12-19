import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { _captureFromRows, encodeChallenge } from './challenge.mjs';
import { decideContract, offerContract, verifyContract, offerQueue } from './interval-policy.mjs';
import { buildRunFeed } from './observer.mjs';

// The first observation of experiments.interval.corpus.cases()[0]. Python's
// single-goal reader supplied the four statuses for this fixed stamp.
const caseId = 'run-7400200';
const sample = _captureFromRows({
  format: 'premisewire/github-checks/1', repository: 'example/paintbox',
  workflow_id: 84044, run_id: 7400200, sha: 'f7d03acf7cc17c67645c6317fc556a9113df2858',
  jobs: { Build: null, Unit: null },
}, { attempt: 1, status: 'completed', conclusion: 'success' },
[[7400200010, 'completed', 'success'], [7400200011, 'completed', 'success']]);
const feed = buildRunFeed({ caseId, samples: [sample] });
const wire = Buffer.from(`wire 1 contract
source observer interval.checked checks.pass checks.steady citation.matches
rule yes release.approved <- checks.pass
rule no !release.approved <- interval.checked
rule wait hold <- release.approved
rule ready constructor <- checks.pass
rule clean !rerun.required <- checks.pass
`);
const rego = Buffer.from(`package release
import rego.v1

decisions := [{"rerun.required": "refuted", "constructor": "supported",
               "hold": "unknown", "release.approved": "conflict"}]
`);
const pin = bytes => createHash('sha256').update(bytes).digest('hex');
const goals = ['release.approved', 'hold', 'constructor', 'rerun.required'];
const contract = { wire: pin(wire), rego: pin(rego), goals };
const opening = { case: caseId, revision: 1, fingerprint: sample.fingerprint, digest: feed.digest };
const host = { case: caseId, grant: 'both', expected: feed.digest, opening, contract,
  reviewer: 'release-desk', epoch: 7 };
const facts = { current: 'yes', continuous: 'yes', citation: 'yes' };
const statuses = { 'rerun.required': 'refuted', constructor: 'supported',
  hold: 'unknown', 'release.approved': 'conflict' };
const answer = { ...facts, action: 'checked', case: caseId, digest: feed.digest, offset: 1,
  revision: 1, reviewer: 'release-desk', epoch: 7, opening, contract,
  answers: goals.map(goal => ({ goal, status: statuses[goal] })) };
const stamp = Buffer.from('c9226bd10cfbeeb0436a31777cfcb2b820a13b5bb4c9fb8d830a861f881e3b96', 'hex');
const denied = { action: 'deny' };
const load = digest => digest === contract.wire ? wire : digest === contract.rego ? rego : null;
const args = [() => host, () => feed, load];

function evaluate(bytes, input) {
  assert.equal(arguments.length, 2);
  assert.deepEqual(bytes, rego);
  assert.deepEqual(input, facts);
  return Object.assign(Object.create(null), statuses);
}

test('both engines produce one ordered decision and can verify each other’s stamp', () => {
  for (const evaluator of [undefined, evaluate]) {
    const log = [];
    const inputs = [
      () => { log.push('auth'); return structuredClone(host); },
      () => { log.push('feed'); return Buffer.from(encodeChallenge(feed) + '\n'); },
      pin => { log.push(pin); return new Uint8Array(load(pin)); },
      evaluator,
    ];
    const schedule = ['auth', 'feed', 'auth', evaluator ? contract.rego : contract.wire,
      'auth', 'auth', 'auth'];
    assert.deepEqual(decideContract(...inputs), answer);
    assert.deepEqual(offerContract(...inputs), stamp);
    assert.deepEqual(verifyContract(new Uint8Array(stamp), ...inputs), answer);
    assert.deepEqual(log, [...schedule, ...schedule, ...schedule]);
  }
});

test('every withdrawal halts further reads and supersedes a proposal mismatch', () => {
  for (const grant of ['none', 'status', 'receipt']) {
    for (const stop of [1, 2, 3, 4, 5]) {
      for (const operation of [decideContract, offerContract, verifyContract.bind(null, stamp),
        verifyContract.bind(null, null)]) {
        let reads = 0, feeds = 0, policies = 0, evaluations = 0;
        const result = operation(
          () => ++reads === stop ? { grant, get contract() { assert.fail('denied read'); } } : host,
          () => { feeds++; return feed; },
          () => { policies++; return rego; },
          () => { evaluations++; return stop === 4 ? null : statuses; },
        );
        assert.deepEqual(result, operation === offerContract ? null : denied);
        assert.deepEqual([reads, feeds, policies, evaluations],
          [stop, Number(stop > 1), Number(stop > 2), Number(stop > 3)]);
      }
    }
  }
  // The Wire reader must also check after loading and before interpreting.
  const bad = Buffer.from('bad syntax');
  const h = { ...host, contract: { ...contract, wire: pin(bad) } };
  assert.deepEqual(decideContract(() => h, () => feed, () => {
    h.grant = 'none';
    return bad;
  }), denied);
});

test('a mutable host cannot silently replace either policy or a nested approval field', () => {
  for (const change of [
    h => { h.contract.rego = '0'.repeat(64); }, h => { h.contract.wire = '0'.repeat(64); },
    h => { h.contract.goals.reverse(); }, h => { h.opening.revision++; },
    h => { h.reviewer = 'replacement'; }, h => { h.epoch++; },
  ]) {
    const h = structuredClone(host);
    assert.equal(offerContract(() => h, () => feed, load,
      () => { change(h); return statuses; }), null);
  }
  const h = structuredClone(host);
  const source = Buffer.from(rego);
  let reads = 0;
  const result = decideContract(() => {
    if (++reads === 3) source.fill(0);
    return h;
  }, () => feed, () => source, (bytes, input) => {
    assert.deepEqual(bytes, rego);
    input.current = 'no';
    return statuses;
  });
  assert.deepEqual(result, answer);
  result.opening.revision++;
  result.contract.goals.pop();
  assert.deepEqual(h, host);
});

test('matching answers alone cannot override different policy bytes, order or evidence', () => {
  const mismatch = /contract delivery differs/;
  for (const override of [
    { epoch: 8 }, { reviewer: 'changed' },
    { contract: { ...contract, rego: 'f'.repeat(64) } },
    { contract: { ...contract, goals: goals.toReversed() } },
  ]) {
    assert.throws(() => verifyContract(stamp, () => ({ ...host, ...override }),
      () => feed, load), mismatch);
  }
  const other = { ...host, contract: { ...contract, wire: 'f'.repeat(64) } };
  assert.throws(() => verifyContract(stamp, () => other, () => feed, load, evaluate), mismatch);
  const later = buildRunFeed({ caseId, samples: [sample, null, sample] });
  const next = [() => ({ ...host, expected: later.digest }), () => later, load];
  assert.deepEqual(decideContract(...next).answers, answer.answers);
  assert.throws(() => verifyContract(stamp, ...next), mismatch);
  assert.throws(() => verifyContract(stamp, ...args,
    () => ({ ...statuses, hold: 'supported' })), mismatch);
  const { contract: pair, ...base } = host;
  const questions = goals.map(goal => ({ goal, policy: pair.wire }));
  const queueStamp = offerQueue(() => ({ ...base, questions }), () => feed, load);
  for (const bad of [queueStamp, stamp.toString('hex'), null, stamp.subarray(1),
    Buffer.concat([stamp, Buffer.of(0)]), new Uint16Array(stamp), Buffer.alloc(32)]) {
    assert.throws(() => verifyContract(bad, ...args), mismatch);
  }
});

test('reject malformed authority before any evidence or getter is read', () => {
  let reads = 0;
  const read = () => { reads++; };
  const accessed = Object.defineProperty([...goals], 0, { get: read });
  const hidden = Object.defineProperty({ ...contract }, 'extra', { value: 1 });
  for (const pair of [
    null, Object.create(contract), new Proxy(contract, { get: read }), hidden,
    { ...contract, get wire() { return read(); } }, { ...contract, [Symbol()]: true },
    { wire: pin(wire), goals }, { rego: pin(rego), goals },
    { ...contract, wire: 'abc' }, { ...contract, rego: pin(rego).toUpperCase() },
    ...[[], null, [1], ['a', 'a'], ['a', , 'c'], ['!no'], ['x'.repeat(65)], accessed,
      new Proxy(goals, { get: read }), Object.assign([...goals], { extra: 1 }),
      Array.from({ length: 33 }, (_, i) => 'g' + i)].map(goals => ({ ...contract, goals })),
  ]) {
    assert.throws(() => decideContract(() => ({ ...host, contract: pair }), read, read, read));
  }
  assert.throws(() => decideContract(() => ({ ...host, questions: [] }), read, read));
  assert.equal(reads, 0);
});

test('the local evaluator receives only the bounded pinned bytes and verified facts', () => {
  let calls = 0;
  const check = () => { calls++; return statuses; };
  for (const bytes of [Buffer.alloc(0), Buffer.alloc(65537), Buffer.from('x'), wire,
    rego.toString(), new Uint16Array(rego), Object.create(Uint8Array.prototype)]) {
    assert.throws(() => offerContract(() => host, () => feed, () => bytes, check));
  }
  assert.throws(() => offerContract(...args, null));
  assert.throws(() => offerContract(() => host, () => ({ ...feed, samples: [] }), load, check));
  assert.equal(calls, 0);
  for (const size of [1, 65536]) {
    const source = Buffer.alloc(size, 1);
    const h = { ...host, contract: { ...contract, rego: pin(source) } };
    const result = decideContract(() => h, () => feed, () => source, check);
    assert.deepEqual(result.answers, answer.answers);
  }
  assert.equal(calls, 2);
});

test('require every authorized status, reject extra fields and never invoke getters', () => {
  let reads = 0;
  const read = () => { reads++; return 'unknown'; };
  for (const result of [
    null, Object.create(statuses), Promise.resolve(statuses), Object.entries(statuses),
    { ...statuses, extra: true }, { ...statuses, get hold() { return read(); } },
    { ...statuses, [Symbol()]: true }, { ...statuses, hold: ['unknown'] },
    { ...statuses, hold: 'yes' }, { ...statuses, hold: undefined },
    new Proxy(statuses, { get: read }), Object.defineProperty({ ...statuses }, 'hold',
      { enumerable: false }),
  ]) {
    assert.throws(() => offerContract(...args, () => result));
  }
  assert.equal(reads, 0);
  for (const goal of ['checks.pass', 'interval.checked', 'absent']) {
    const h = { ...host, contract: { ...contract, goals: [...goals, goal] } };
    assert.throws(() => decideContract(() => h, () => feed, load), /derived/);
  }
});
