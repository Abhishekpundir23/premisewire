import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import {
  buildActionMenu, checkBuildAction, recommendBuildAction, verifyBuildActionMenu,
} from './build-actions.mjs';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { answerBuildFollowup, planBuildFollowup } from './build-followup.mjs';
import { bookmarkBuildFollowup, refreshBuildFollowup } from './build-reopen.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(packet(value)).digest('hex');

function captures(width, each = false) {
  const names = ['Build', 'Unit', 'Web'].slice(0, width);
  const base = {
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40),
    jobs: Object.fromEntries(names.map(name => [name, null])),
  };
  const steps = each ? [0, 1, 2, 3] : [0, width];
  return steps.map(n => _captureFromRows(base, {
    attempt: 1, status: n === width ? 'completed' : 'in_progress',
    conclusion: n === width ? 'success' : null,
  }, names.map((_, i) => [101 + i, i < n ? 'completed' : 'queued', i < n ? 'success' : null])));
}

function issue(context, question, first, revision = 2) {
  const archive = question.question.side === 'left' ? 'qa-log' : 'release-log';
  const scope = { archive, revision, explanation: hash(question) };
  const row = {
    format: 'premisewire/build-publications/1', ...scope, question: question.question, first,
  };
  const grant = { format: 'premisewire/build-lookup/1', ...scope, record: hash(row) };
  const permission = { format: 'premisewire/build-archive/1', ...scope, target: hash([archive, revision]) };
  const state = { format: 'premisewire/build-authority/1', generation: revision + 3, context, permission, grant };
  return { row, state };
}

const options = ['keep', 'replace', 'first', 'plan', 'hold', 'read'];
const letter = (menu, action) => 'ABCDEF'[menu.options.indexOf(action)];

function review({ shared = false, gap = false } = {}) {
  const width = shared ? 3 : 2;
  const left = captures(width), right = captures(width, shared);
  const expected = pinBuild(left, right);
  const report = explainBuild(left, right, expected);
  const first = issue(report.context, report, [107641, 107642]);
  const request = [packet(report), left, right, expected, first.state.grant, () => first.row];
  const prior = answerBuild(...request);
  const plan = planBuildFollowup(packet(prior), ...request);
  const second = issue(report.context, plan, gap ? [1, null] : shared ? [107642, 107643] : [1, 2]);
  const reply = answerBuildFollowup(packet(plan), packet(prior), ...request,
    second.state.grant, () => second.row);
  const states = { format: 'premisewire/build-followup-authority/1', first: first.state, second: second.state };
  const original = [packet(reply), packet(plan), packet(prior), packet(report), left, right, expected];
  const readers = [() => states, () => first.row, () => second.row];
  const bookmark = bookmarkBuildFollowup(...original, ...readers);
  const f = { bookmark, states, first: first.row, second: second.row };
  const calls = [];
  f.args = [...original, bookmark,
    () => { calls.push('A'); return states; },
    () => { calls.push('1'); return f.first; },
    () => { calls.push('2'); return f.second; },
  ];
  f.order = () => calls.splice(0).join('');
  f.replace = (key, positions) => {
    const update = issue(report.context, key === 'first' ? report : plan, positions, 3);
    f.states[key] = update.state;
    f[key] = update.row;
  };
  return f;
}

test('each host rotation binds the same checked facts to different letters and decisions', () => {
  const f = review();
  const refresh = hash(refreshBuildFollowup(...f.args));
  assert.equal(f.order(), 'A1A2A1A');
  for (let rotation = 0; rotation < 6; rotation++) {
    const args = [...f.args, rotation];
    const menu = buildActionMenu(...args);
    assert.deepEqual(menu, {
      format: 'premisewire/build-action-menu/1', refresh,
      facts: { jobs: 2, verdict: 'same', saved: 'same', status: 'current',
        first: null, second: 'before', evidence: 'same' },
      options: [...options.slice(rotation), ...options.slice(0, rotation)],
    });
    assert.equal(f.order(), 'A1A2A1A');
    const data = new Uint8Array(packet(menu));
    const decision = { format: 'premisewire/build-action/1', menu: hash(menu), action: 'keep' };
    assert.deepEqual(verifyBuildActionMenu(data, ...args), menu);
    assert.equal(f.order(), 'A1A2A1A');
    assert.deepEqual(recommendBuildAction(data, ...args), decision);
    assert.equal(f.order(), 'A1A2A1A');
    for (const action of options) {
      const propose = () => checkBuildAction(data, letter(menu, action), ...args);
      if (action === 'keep') assert.deepEqual(propose(), decision);
      else assert.throws(propose);
      assert.equal(f.order(), action === 'read' ? '' : 'A1A2A1A');
    }
  }
});

test('fresh findings distinguish changed records, obsolete plans, gaps and withheld replies', () => {
  for (const [setup, status, first, second, evidence, action, order] of [
    [{ gap: true }, 'current', null, null, 'uncertain', 'keep', 'A1A2A1A'],
    [{ second: [1, 2] }, 'replaced', null, 'before', 'same', 'replace', 'A1A2A1A'],
    [{ second: [2, 1] }, 'replaced', null, 'after', 'different', 'replace', 'A1A2A1A'],
    [{ second: [2, null] }, 'replaced', null, null, 'uncertain', 'replace', 'A1A2A1A'],
    [{ shared: true, first: [3, 1] }, 'replan', 'after', null, 'different', 'first', 'A1A'],
    [{ first: [1, 1] }, 'replan', 'together', null, 'uncertain', 'plan', 'A1A'],
    [{ first: [1, null] }, 'replan', null, null, 'uncertain', 'hold', 'A1A'],
    [{}, 'withdrawn', null, null, null, 'hold', 'A'],
    [{}, 'recaptured', null, null, null, 'hold', 'A'],
    [{}, 'unavailable', null, null, null, 'hold', 'A1A2A'],
    [{}, 'changed', null, null, null, 'hold', 'A1A'],
  ]) {
    const f = review(setup);
    if (setup.first) f.replace('first', setup.first);
    if (setup.second) f.replace('second', setup.second);
    if (status === 'withdrawn') Object.assign(f.states.second, { permission: null, grant: null });
    if (status === 'recaptured') f.states.first.context = 'b'.repeat(64);
    if (status === 'unavailable') f.second = null;
    if (status === 'changed') {
      const sample = f.args[8];
      let count = 0;
      f.args[8] = () => {
        const state = structuredClone(sample());
        state.second.generation += count++ % 2;
        return state;
      };
    }
    const menu = buildActionMenu(...f.args);
    assert.deepEqual(menu.facts, {
      jobs: setup.shared ? 3 : 2, verdict: 'same', saved: setup.gap ? 'uncertain' : 'same',
      status, first, second, evidence,
    });
    assert.equal(f.order(), order);
    const decision = recommendBuildAction(packet(menu), ...f.args);
    assert.equal(decision.action, action);
    assert.equal(f.order(), order);
    assert.deepEqual(checkBuildAction(packet(menu), letter(menu, action), ...f.args), decision);
    assert.equal(f.order(), order);
    if (action !== 'keep') {
      assert.throws(() => checkBuildAction(packet(menu), 'A', ...f.args));
      assert.equal(f.order(), order);
    }
  }
});

test('malformed proposals, menus and rotations fail before any authority or archive call', () => {
  const f = review();
  const menu = buildActionMenu(...f.args);
  const data = packet(menu);
  f.order();
  for (const value of [undefined, null, false, 0, '', 'a', 'G', 'AA', ' A', 'A\n', 'A ', 'Ａ',
    'keep', ['A'], Buffer.from('A'), new String('A'), { toString: () => 'A' }]) {
    assert.throws(() => checkBuildAction(data, value, ...f.args));
  }
  for (const value of [undefined, null, false, true, 6, -1, 0.5, NaN, '1', 1n]) {
    assert.throws(() => buildActionMenu(...f.args, value));
    assert.throws(() => checkBuildAction(data, 'A', ...f.args, value));
  }
  assert.throws(() => buildActionMenu(...f.args.slice(0, -1)));
  assert.throws(() => verifyBuildActionMenu(data, ...f.args, 0, 0));
  assert.throws(() => recommendBuildAction(data, ...f.args, 1));
  for (const bad of [null, undefined, encode(menu), Buffer.alloc(0), Buffer.alloc(4097),
    Buffer.from('['), packet(null), Buffer.from(encode(menu) + '\n'),
    Buffer.from('{"format":"' + menu.format + '",' + encode(menu).slice(1)),
    packet({ ...menu, format: 'other' }), packet({ ...menu, extra: true }),
    packet({ ...menu, options: options.toReversed() }), packet({ ...menu, refresh: 'x' }),
    packet({ ...menu, facts: { ...menu.facts, jobs: true } })]) {
    assert.throws(() => verifyBuildActionMenu(bad, ...f.args));
    assert.throws(() => checkBuildAction(bad, 'A', ...f.args));
  }
  assert.equal(f.order(), '');
});

test('a new generation invalidates even identical facts and a correct proposal', () => {
  const f = review();
  const menu = buildActionMenu(...f.args);
  const data = packet(menu);
  f.states.first.generation++;
  const updated = buildActionMenu(...f.args);
  assert.deepEqual(updated.facts, menu.facts);
  assert.notEqual(updated.refresh, menu.refresh);
  f.order();
  for (const bad of [data, packet({ ...updated, facts: { ...updated.facts, saved: 'different' } })]) {
    assert.throws(() => verifyBuildActionMenu(bad, ...f.args));
    assert.throws(() => recommendBuildAction(bad, ...f.args));
    assert.throws(() => checkBuildAction(bad, 'A', ...f.args));
    assert.equal(f.order(), 'A1A2A1A'.repeat(3));
  }
  f.replace('first', [2, 1]);
  assert.throws(() => checkBuildAction(data, 'D', ...f.args));
  assert.equal(f.order(), 'A1A');
});

test('stop at mutation of the menu or protected inputs and reject unsafe authority readers', () => {
  for (const [index, order] of [[8, 'A'], [9, 'A1'], [10, 'A1A2']]) {
    const f = review();
    const data = packet(buildActionMenu(...f.args));
    f.order();
    const read = f.args[index];
    f.args[index] = () => { data[0] ^= 1; return read(); };
    assert.throws(() => checkBuildAction(data, 'A', ...f.args));
    assert.equal(f.order(), order);
  }
  const f = review();
  const data = packet(buildActionMenu(...f.args));
  f.order();
  let calls = 0;
  const bad = () => { calls++; };
  for (const reader of [async () => bad(), function* () { bad(); }, new Proxy(bad, { apply: bad })]) {
    f.args[8] = reader;
    assert.throws(() => recommendBuildAction(data, ...f.args));
  }
  assert.equal(calls, 0);
  assert.equal(f.order(), '');
  f.args[8] = () => { f.bookmark.first = f.bookmark.answer; return f.states; };
  assert.throws(() => checkBuildAction(data, 'A', ...f.args));
  assert.equal(f.order(), '');
});
