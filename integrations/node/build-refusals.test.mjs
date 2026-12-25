import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { buildActionMenu, explainBuildRefusal, verifyBuildRefusal } from './build-actions.mjs';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { answerBuildFollowup, planBuildFollowup } from './build-followup.mjs';
import { bookmarkBuildFollowup } from './build-reopen.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(packet(value)).digest('hex');
const format = 'premisewire/build-refusal/1';
const refresh = { format, reason: 'refresh', next: 'review' };
const invalid = { format, reason: 'invalid', next: 'retry' };
const forbidden = { format, reason: 'forbidden', next: 'stop' };
const letter = (menu, action) => 'ABCDEF'[menu.options.indexOf(action)];

function fixture(shared = false) {
  const names = ['InternalBuild', 'InternalUnit', 'InternalWeb'].slice(0, shared ? 3 : 2);
  const base = {
    format: 'premisewire/github-checks/1', repository: 'example/not-for-display',
    workflow_id: 52, run_id: 467, sha: '5'.repeat(40),
    jobs: Object.fromEntries(names.map(name => [name, null])),
  };
  const poll = n => _captureFromRows(base, {
    attempt: 1, status: n === names.length ? 'completed' : 'in_progress',
    conclusion: n === names.length ? 'success' : null,
  }, names.map((_, i) => [238 + i, i < n ? 'completed' : 'queued', i < n ? 'success' : null]));
  const left = [poll(0), poll(names.length)];
  const right = shared ? [0, 1, 2, 3].map(poll) : structuredClone(left);
  const views = [left, right, pinBuild(left, right)];
  const report = explainBuild(...views);
  const authority = { format: 'premisewire/build-followup-authority/1' };
  const rows = {};
  function publish(key, source, first) {
    const revision = (authority[key]?.generation ?? 0) + 1;
    const archive = 'internal-' + source.question.side;
    const scope = { archive, revision, explanation: hash(source) };
    rows[key] = {
      format: 'premisewire/build-publications/1', ...scope, question: source.question, first,
    };
    authority[key] = {
      format: 'premisewire/build-authority/1', generation: revision, context: report.context,
      grant: { format: 'premisewire/build-lookup/1', ...scope, record: hash(rows[key]) },
      permission: { format: 'premisewire/build-archive/1', ...scope, target: hash([archive, revision]) },
    };
  }
  publish('first', report, [86700, 86701]);
  const request = [packet(report), ...views, authority.first.grant, () => rows.first];
  const first = packet(answerBuild(...request));
  const plan = planBuildFollowup(first, ...request);
  publish('second', plan, shared ? [86701, 86702] : [97400, 97401]);
  const second = answerBuildFollowup(packet(plan), first, ...request,
    authority.second.grant, () => rows.second);
  const original = [packet(second), packet(plan), first, packet(report), ...views];
  const bookmark = bookmarkBuildFollowup(...original, () => authority, () => rows.first, () => rows.second);
  let trace = '';
  const args = [...original, bookmark, () => { trace += 'A'; return authority; },
    () => { trace += '1'; return rows.first; }, () => { trace += '2'; return rows.second; }];
  const reads = expected => { assert.equal(trace, expected); trace = ''; };
  const change = (key, positions) => publish(key, key === 'first' ? report : plan, positions);
  return { args, reads, authority, change };
}

test('each detailed packet binds the exact menu and proposal, never an accepted letter', () => {
  for (const [key, positions, reason, next, message] of [
    [null, null, 'unchanged', 'keep',
      'Both answers are still current. Keep the checked comparison, including any uncertainty.'],
    ['second', [1, null], 'superseded', 'replace',
      'The saved second answer has changed. Use the replacement, including any uncertainty.'],
    ['first', [3, 1], 'settled', 'first',
      'The revised first answer settles the comparison. Use it alone and retire the old plan.'],
    ['first', [1, 1], 'dependent', 'plan',
      'The first answer changed and the comparison is still open. Prepare a new question and seek permission.'],
  ]) {
    const { args, reads, change } = fixture(next === 'first');
    if (key) change(key, positions);
    const order = key === 'first' ? 'A1A' : 'A1A2A1A';
    const menu = buildActionMenu(...args);
    const data = new Uint8Array(packet(menu));
    reads(order);
    const proposal = letter(menu, 'hold');
    const result = explainBuildRefusal(data, proposal, ...args);
    reads(order);
    const binding = hash({ menu: hash(menu), proposal });
    assert.deepEqual(result, { format, reason, next, binding });
    const bytes = new Uint8Array(packet(result));
    assert.equal(verifyBuildRefusal(bytes, data, proposal, ...args), message);
    reads(order);
    const other = next === 'keep' ? 'B' : 'A';
    assert.throws(() => verifyBuildRefusal(bytes, data, other, ...args));
    reads(order);
    const correct = letter(menu, next);
    assert.throws(() => explainBuildRefusal(data, correct, ...args));
    assert.throws(() => verifyBuildRefusal(bytes, data, correct, ...args));
    reads(order.repeat(2));
    assert.throws(() => verifyBuildRefusal(packet(refresh), data, proposal, ...args));
    reads(order);
  }
});

test('static reasons require valid menu bytes and consult no reader under any rotation', () => {
  const { args, reads } = fixture();
  for (let n = 0; n < 6; n++) {
    const menu = buildActionMenu(...args, n);
    reads('A1A2A1A');
    const data = packet(menu);
    const read = letter(menu, 'read');
    assert.deepEqual(explainBuildRefusal(data, read, ...args, n), forbidden);
    assert.equal(verifyBuildRefusal(packet(forbidden), data, read, ...args, n),
      'A saved plan cannot authorize an archive read. Stop and request separate permission.');
    for (const label of [null, undefined, 1, false, 'Ａ', 'A\n', 'a', 'G', 'AB', [], 'internal-left']) {
      assert.deepEqual(explainBuildRefusal(data, label, ...args, n), invalid);
      assert.equal(verifyBuildRefusal(packet(invalid), data, label, ...args, n),
        'Choose one letter from A through F. Submit it with the displayed menu.');
    }
    assert.throws(() => explainBuildRefusal(data, read, ...args, (n + 1) % 6));
    assert.throws(() => explainBuildRefusal(data, null, ...args, false));
    assert.throws(() => verifyBuildRefusal(packet(invalid), data, read, ...args, n));
    assert.throws(() => verifyBuildRefusal(packet(forbidden), data, null, ...args, n));
    for (const value of [null, Buffer.alloc(4097), packet({ ...menu, jobs: 2 }), Buffer.from(encode(menu) + '\n')]) {
      assert.throws(() => explainBuildRefusal(value, null, ...args, n));
      assert.throws(() => verifyBuildRefusal(packet(forbidden), value, read, ...args, n));
    }
    reads('');
  }
});

test('a renewal with identical visible facts invalidates even a matching letter and old advice', () => {
  const { args, reads, authority } = fixture();
  const previous = buildActionMenu(...args);
  const data = packet(previous);
  const saved = packet(explainBuildRefusal(data, 'B', ...args));
  authority.second.generation++;
  const current = buildActionMenu(...args);
  assert.deepEqual(previous.facts, current.facts);
  assert.notEqual(previous.refresh, current.refresh);
  reads('A1A2A1A'.repeat(3));
  assert.deepEqual(explainBuildRefusal(data, 'A', ...args), refresh);
  assert.deepEqual(explainBuildRefusal(data, 'B', ...args), refresh);
  assert.equal(verifyBuildRefusal(packet(refresh), data, 'B', ...args),
    'This review cannot support a finding. Withhold the comparison and start a fresh review.');
  assert.throws(() => verifyBuildRefusal(saved, data, 'B', ...args));
  assert.throws(() => verifyBuildRefusal(saved, packet(current), 'B', ...args));
  reads('A1A2A1A'.repeat(5));
});

test('every withheld finding gives the same anonymous response, even with a stale menu', () => {
  for (const [status, order] of [
    ['withdrawn', 'A'], ['unavailable', 'A1A2A'], ['recaptured', 'A'],
    ['replan', 'A1A'], ['changed', 'A1A'],
  ]) {
    const { args, reads, authority, change } = fixture();
    const old = packet(buildActionMenu(...args));
    const saved = packet(explainBuildRefusal(old, 'B', ...args));
    reads('A1A2A1A'.repeat(2));
    if (status === 'withdrawn') Object.assign(authority.second, { grant: null, permission: null });
    if (status === 'recaptured') authority.first.context = '7'.repeat(64);
    if (status === 'unavailable') {
      const lookup = args[10];
      args[10] = () => { lookup(); throw new Error('private-archive-path'); };
    }
    if (status === 'replan') change('first', [2, null]);
    if (status === 'changed') {
      const sample = args[8];
      let count = 0;
      args[8] = () => {
        const state = structuredClone(sample());
        if (count++ % 2) Object.assign(state.first, { grant: null, permission: null });
        return state;
      };
    }
    const menu = buildActionMenu(...args);
    assert.equal(menu.facts.status, status);
    reads(order);
    for (const data of [old, packet(menu)]) {
      const result = explainBuildRefusal(data, 'A', ...args);
      assert.deepEqual(result, refresh);
      assert.equal(verifyBuildRefusal(packet(result), data, 'A', ...args),
        'This review cannot support a finding. Withhold the comparison and start a fresh review.');
      assert.throws(() => verifyBuildRefusal(saved, data, 'B', ...args));
      reads(order.repeat(3));
    }
    assert.throws(() => explainBuildRefusal(packet(menu), 'E', ...args));
    reads(order);
  }
});

test('reject malformed reports before I/O, recompute well-formed reports independently', () => {
  const { args, reads } = fixture();
  const data = packet(buildActionMenu(...args));
  const report = explainBuildRefusal(data, 'B', ...args);
  reads('A1A2A1A'.repeat(2));
  for (const bad of [
    null, encode(report), Buffer.alloc(0), Buffer.alloc(1025), Buffer.from('['), Buffer.from([0xfe]),
    packet(null), packet({}), Buffer.from(encode(report) + '\n'),
    Buffer.from('{"format":"premisewire/build-refusal/1",' + encode(report).slice(1)),
    Buffer.from(JSON.stringify(report)), packet({ ...report, extra: true }),
    packet({ ...report, format: 'other' }), packet({ ...report, reason: 'constructor' }),
    packet({ ...report, reason: ['unchanged'] }), packet({ ...report, next: 'replace' }),
    packet({ ...report, binding: null }), packet({ ...report, binding: 'A'.repeat(64) }),
    packet({ format, reason: 'unchanged', next: 'keep' }),
    packet({ ...refresh, binding: report.binding }), packet({ ...invalid, binding: null }),
  ]) assert.throws(() => verifyBuildRefusal(bad, data, 'B', ...args));
  reads('');
  for (const change of [{ binding: '0'.repeat(64) }, { reason: 'dependent', next: 'plan' }]) {
    assert.throws(() => verifyBuildRefusal(packet({ ...report, ...change }), data, 'B', ...args));
    reads('A1A2A1A');
  }
});

test('changes to menu or report stop verification at each reader boundary', () => {
  for (const [index, order] of [[8, 'A'], [9, 'A1'], [10, 'A1A2']]) {
    for (const subject of ['menu', 'report']) {
      const { args, reads } = fixture();
      const data = packet(buildActionMenu(...args));
      const bytes = packet(explainBuildRefusal(data, 'B', ...args));
      reads('A1A2A1A'.repeat(2));
      const target = subject === 'menu' ? data : bytes;
      const read = args[index];
      args[index] = () => { target[0] ^= 1; return read(); };
      assert.throws(() => verifyBuildRefusal(bytes, data, 'B', ...args));
      reads(order);
    }
  }
});

test('bad saved inputs and authority errors cannot be mistaken for stale evidence', () => {
  const { args, reads } = fixture();
  const data = packet(buildActionMenu(...args));
  reads('A1A2A1A');
  for (const broken of [undefined, async () => null, () => { throw new Error('private-path'); }]) {
    args[8] = broken;
    assert.throws(() => explainBuildRefusal(data, 'B', ...args), /authority|approvals/);
    assert.throws(() => verifyBuildRefusal(packet(refresh), data, 'B', ...args), /authority|approvals/);
  }
  reads('');
  const original = fixture();
  original.args[0][0] ^= 1;
  assert.throws(() => explainBuildRefusal(data, 'B', ...original.args));
  assert.throws(() => verifyBuildRefusal(packet(refresh), data, 'B', ...original.args));
  original.reads('');
});
