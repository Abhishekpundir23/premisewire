import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { proposeScope } from './intent.mjs';
import { resolveConfirmedScope } from './scope-confirm.mjs';
import { scopeRequest } from './scope.mjs';

const capture = name => JSON.parse(readFileSync(
  new URL(`../../examples/rerun/${name}.json`, import.meta.url), 'utf8'));
const before = capture('before');
const after = capture('after');
const caseId = 'parcel';
const baseline = before.fingerprint;
const statusOnly = { status: 'yes', receipt: 'no', clarify: 'no' };

test('all 27 combinations produce exactly one ordinary scope request', () => {
  const actions = new Map([
    ['yes/no/no', 'status'], ['no/yes/no', 'receipt'], ['yes/yes/no', 'both'],
  ]);
  const answers = ['no', 'unsure', 'yes'];
  for (const status of answers) {
    for (const receipt of answers) {
      for (const clarify of answers) {
        const input = Object.freeze({ clarify, status, receipt });
        const key = [status, receipt, clarify].join('/');
        const expected = scopeRequest(caseId, baseline, actions.get(key) ?? 'clarify');
        assert.deepEqual(proposeScope(caseId, baseline, input), expected, key);
      }
    }
  }
  const plain = Object.assign(Object.create(null), statusOnly);
  assert.deepEqual(proposeScope(caseId, baseline, plain), scopeRequest(caseId, baseline, 'status'));
});

test('malformed or incomplete judgments fail without running accessors', () => {
  let reads = 0;
  const accessor = { ...statusOnly, get status() { reads++; return 'yes'; } };
  const proxy = new Proxy(statusOnly, { ownKeys() { reads++; return Object.keys(statusOnly); } });
  const hidden = Object.defineProperty({ ...statusOnly }, 'grant', { value: 'both' });
  const inherited = Object.assign(Object.create({ status: 'yes' }), { receipt: 'no', clarify: 'no' });
  for (const bad of [
    undefined, null, true, 3, 'yes', ['yes', 'no', 'no'], {}, accessor, proxy, hidden, inherited,
    { status: 'yes', receipt: 'no' }, { ...statusOnly, [Symbol('more')]: 'no' },
    { ...statusOnly, grant: 'both' }, { ...statusOnly, confirmed: 'status' },
    { status: 'yes', receipt: 'no', unsure: 'no' },
  ]) {
    assert.throws(() => proposeScope(caseId, baseline, bad), /Expected/);
  }
  for (const key of Object.keys(statusOnly)) {
    for (const invalid of ['Yes', 'unknown', 'no ', null, undefined, 1, true, ['yes'], {}]) {
      const input = { ...statusOnly, clarify: 'yes', [key]: invalid };
      assert.throws(() => proposeScope(caseId, baseline, input), /Expected/);
    }
  }
  assert.equal(reads, 0);
});

test('case and fingerprint validation still apply to a clarification', () => {
  const unclear = { ...statusOnly, status: 'unsure' };
  assert.throws(() => proposeScope('Bad case', baseline, unclear), /case ID/);
  assert.throws(() => proposeScope(caseId, 'bad', unclear), /baseline/);
});

test('only a matching confirmation and sufficient grant allow evidence reads', () => {
  const wire = judgments => encodeChallenge(proposeScope(caseId, baseline, judgments));
  const proposal = wire(statusOnly);
  const calls = [];
  const host = {
    caseId, baseline, confirmed: 'status', grant: 'both',
    load: () => { calls.push('load'); return [before, after]; },
    latest: () => { calls.push('latest'); return after.fingerprint; },
  };
  assert.throws(() => resolveConfirmedScope(proposal, { ...host, confirmed: 'both' }),
    /independently confirmed/);
  const denied = resolveConfirmedScope(proposal, { ...host, grant: 'receipt' });
  assert.equal(denied.outcome, 'denied');
  assert.equal(denied.answer, null);
  const uncertain = wire({ ...statusOnly, receipt: 'unsure' });
  const withheld = resolveConfirmedScope(uncertain, { ...host, confirmed: 'clarify' });
  assert.equal(withheld.outcome, 'clarify');
  assert.equal(withheld.answer, null);
  assert.deepEqual(calls, []);
  const answer = resolveConfirmedScope(proposal, host);
  assert.equal(answer.outcome, 'answered');
  assert.deepEqual(answer.answer, { status: 'unknown' });
  assert.deepEqual(calls, ['load', 'latest']);
  const stale = resolveConfirmedScope(proposal, { ...host, latest: () => baseline });
  assert.equal(stale.outcome, 'superseded');
  assert.equal(stale.answer, null);
});
