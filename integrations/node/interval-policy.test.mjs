import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { intervalDecision, offerInterval, verifyInterval } from './interval-policy.mjs';
import { buildRunFeed } from './observer.mjs';

// The opening from experiments.interval.corpus.cases()[0]. Keep the vector
// fixed so this suite runs in a Node-only consumer without the Python package.
const sample = {
  attempt: 1, format: 'premisewire/github-checks/1',
  fingerprint: '72963aeb2cdfeda4e8956be24530ecdabe08189d612c46f86da1bdc510d0d4e2',
  jobs: {
    Build: { conclusion: 'success', id: 7400200010, state: 'supported', status: 'completed' },
    Unit: { conclusion: 'success', id: 7400200011, state: 'supported', status: 'completed' },
  },
  receipt: {
    facts: {
      'job1:1': 'ae9fe27cda74232ab0a8f99c2d36dbfdf0d48672afe0a7bd8bf99d69f92bfc00',
      'job2:1': 'd240b01525c1c1a46432d2b9b48cb78c8a01cda884754d1deb88a2bc0c60d842',
    },
    format: 'premisewire/receipt/1', goal: 'checks.pass',
    policy: '9c8dc1fd101854bc372fa7485a8995f678dbb588fafa6356a97e76b05fb49176',
    status: 'supported',
  },
  repository: 'example/paintbox', run_conclusion: 'success', run_id: 7400200,
  run_status: 'completed', sha: 'f7d03acf7cc17c67645c6317fc556a9113df2858',
  snapshot: 'e521c1b651193c1ee34508a24a14be184c428c58c5f616e25373bba40b45fb61',
  status: 'supported', workflow_id: 84044,
};
const caseId = 'run-7400200';
const feed = buildRunFeed({ caseId, samples: [sample] });
const head = { case: caseId, revision: 1, fingerprint: sample.fingerprint, digest: feed.digest };
const header = `wire 1 review.1
source observer interval.checked checks.pass checks.steady citation.matches
`;
const policy = Buffer.from(header + `rule repeat !review.required <- clear
rule incident review.required <- !checks.steady
rule clean clear <- checks.pass & checks.steady & citation.matches
`);
const host = { caseId, opening: head, expected: feed.digest, grant: 'both', goal: 'review.required',
  policyDigest: '34dbf7b5bdf6110d23f414b0f82c52d2ebbaab90df01c72163b98c224ac6dcaa' };
const pin = bytes => createHash('sha256').update(bytes).digest('hex');
const answer = { action: 'checked', case: caseId, offset: 1, revision: 1,
  digest: 'ba0820faf533f2fdc9cd215bb00847e1aef5376621f97f4a8772a9df7276a638',
  current: 'yes', continuous: 'yes', citation: 'yes', policy: host.policyDigest,
  goal: host.goal, status: 'refuted', fired: ['clean', 'repeat'] };

test('the Python vector agrees on the decision, canonical JSON, executable text and stamp', () => {
  assert.deepEqual(intervalDecision(feed, new Uint8Array(policy), host), answer);
  const evidence = `"run-7400200 1..1 sha256 ${answer.digest} goal review.required"\n`;
  const program = policy + 'observer:1 + interval.checked ' + evidence +
    'observer:2 + checks.pass ' + evidence + 'observer:3 + checks.steady ' + evidence +
    'observer:4 + citation.matches ' + evidence;
  const stamp = '3f744c958c870917a4f8aa4aa5b55bec9aec847e73cc15c8145060af4039a310';
  for (const [kind, expected] of [
    ['json', Buffer.from(encodeChallenge(answer) + '\n')],
    ['program', Buffer.from(program)],
    ['stamp', Buffer.from(stamp, 'hex')],
  ]) {
    const offered = offerInterval(feed, policy, host, kind);
    assert.deepEqual(offered, expected);
    assert.deepEqual(verifyInterval(new Uint8Array(offered), feed, policy, host, kind), answer);
    const edited = Buffer.from(offered);
    edited[0] ^= 1;
    for (const bad of [null, offered.toString(), edited, offered.subarray(1)]) {
      assert.throws(() => verifyInterval(bad, feed, policy, host, kind), /interval delivery differs/);
    }
    const other = Buffer.from(policy.toString().replace('review.1', 'review.2'));
    assert.throws(() => verifyInterval(offered, feed, other,
      { ...host, policyDigest: pin(other) }, kind), /interval delivery differs/);
    assert.throws(() => verifyInterval(offered, feed, policy,
      { ...host, goal: 'clear' }, kind), /interval delivery differs/);
  }
});

test('one conflict blocks both signs downstream and an outage stays unknown', () => {
  const both = Buffer.from(header + `rule yes constructor <- checks.steady
rule no !constructor <- interval.checked
rule requires review.required <- constructor
rule exempts !review.required <- !constructor
`);
  const pins = { ...host, policyDigest: pin(both) };
  const result = intervalDecision(feed, both, pins);
  assert.equal(result.status, 'unknown');
  assert.deepEqual(result.fired, ['no', 'yes']);
  assert.equal(intervalDecision(feed, both, { ...pins, goal: 'constructor' }).status, 'conflict');
  const outage = buildRunFeed({ caseId, samples: [sample, null] });
  const changed = { ...host, expected: outage.digest };
  assert.equal(intervalDecision(outage, policy, changed).status, 'unknown');
  const doc = offerInterval(outage, policy, changed, 'program').toString();
  assert.match(doc, /observer:1 \+ interval\.checked/);
  assert.doesNotMatch(doc, /observer:2/);
  const stale = offerInterval(feed, policy, host, 'stamp');
  assert.throws(() => verifyInterval(stale, outage, policy, changed, 'stamp'), /delivery differs/);
});

test('each grant gates all reads, including byte and policy validation', () => {
  for (const grant of ['status', 'receipt', 'none']) {
    const denied = { grant, get goal() { assert.fail('read goal'); },
      get policyDigest() { assert.fail('read pin'); }, get opening() { assert.fail('read opening'); } };
    assert.deepEqual(intervalDecision(null, null, denied), { action: 'deny' });
    assert.equal(offerInterval(null, null, denied, null), null);
    assert.deepEqual(verifyInterval(null, null, null, denied, null), { action: 'deny' });
  }
  assert.throws(() => intervalDecision(feed, policy, { ...host, grant: 'typo' }));
  assert.throws(() => intervalDecision(feed, policy, { ...host, policyDigest: '0'.repeat(64) }));
  assert.throws(() => intervalDecision(feed, policy.toString(), host));
  assert.throws(() => offerInterval(feed, policy, host, 'other'));
  for (const goal of ['checks.pass', 'absent', '!review.required', null, ['review.required']]) {
    assert.throws(() => intervalDecision(feed, policy, { ...host, goal }));
  }
});

test('canonical grammar, limits and graph checks apply even outside the requested goal', () => {
  const src = policy.toString();
  const long = Array.from({ length: 32 }, (_, n) =>
    `rule id${n} n${n} <- ${n ? 'n' + (n - 1) : 'checks.pass'}\n`).reverse().join('');
  const chain = Buffer.from(header + long);
  const check = bytes => intervalDecision(feed, bytes, { ...host, policyDigest: pin(bytes) });
  assert.equal(intervalDecision(feed, chain,
    { ...host, goal: 'n31', policyDigest: pin(chain) }).fired.length, 32);
  for (const invalid of [
    '', header, src.trimEnd(), src + '\n', src.replaceAll('\n', '\r\n'), src.replace('wire', 'wire '),
    src.replace('observer', 'second'), src.replace('clean', 'bad.id'), src.replace('clear', 'ghost'),
    src + 'observer:1 + checks.steady "bad"\n', src + '# comment\n',
    src + 'rule x unused <- unused\n', src + 'rule x unused <- unknown\n',
    src + 'rule x checks.steady <- interval.checked\n', src + 'rule clean z <- checks.steady\n',
    src + 'rule x z <- checks.pass & !checks.pass\n', src + 'rule x !z <- !!checks.pass\n',
    src + 'rule x z <- checks.pass | checks.steady\n', src + long,
    src.replace('review.1', 'x'.repeat(65)), src.replace('clean', 'x'.repeat(49)),
    src.replace('review.1', 'hëader'), Buffer.from(src, 'ascii').map((b, i) => i ? b : b | 128),
    Buffer.alloc(8193),
  ]) assert.throws(() => check(Buffer.from(invalid)));
});
