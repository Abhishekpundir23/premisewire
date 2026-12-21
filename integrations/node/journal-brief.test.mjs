import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { decisionBrief, verifyBrief } from './journal-brief.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'release',
  sources: { lab: ['passed', 'manual'], desk: ['blocked', 'ignored'] },
  rules: [
    { id: 'ready', head: 'ship', body: ['tests.ok'] },
    { id: 'hold', head: '!ship', body: ['!gate'] },
    { id: 'tests', head: 'tests.ok', body: ['passed'] },
    { id: 'backup', head: 'tests.ok', body: ['manual'] },
    { id: 'blocked', head: '!gate', body: ['blocked'] },
  ],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const interval = (journal, start = 1) => ({ since: journal.pins[start], target: journal.pin });

function fixture(input = policy) {
  const receiver = 'reviewer';
  const root = new Journal({ policy: input, receiver });
  const writers = Object.fromEntries(Object.keys(input.sources).map(agent =>
    [agent, new Writer({ agent, policy: root.policyId, sources: input.sources })]));
  function saved(...boundaries) {
    const events = Object.values(writers).flatMap(writer => writer.packet().events);
    return new Journal({ policy: input, receiver, events, boundaries });
  }
  return { ...writers, saved };
}

function read(journal, goal = 'ship', start = 1) {
  const scope = interval(journal, start);
  const wire = decisionBrief(journal, goal, scope);
  const result = verifyBrief(new Uint8Array(wire), journal, goal, scope);
  assert.ok(Buffer.isBuffer(wire));
  assert.equal(wire.toString(), encode(result));
  const receipt = new Watch(journal, [goal]).receipt(goal);
  assert.equal(result.receipt, createHash('sha256').update(encode(receipt)).digest('hex'));
  return result;
}

test('same events produce a return, a steady decision or an unresolved gap', () => {
  const { lab, desk, saved } = fixture();
  const start = commit(lab.assert('passed', 'Original test'));
  const block = desk.assert('blocked', 'Private failure description');
  const lift = desk.retract(block, 'Wrong build');
  const split = saved(start, commit(block), commit(lift));
  const atomic = saved(start, commit(block, lift));
  const lost = saved(start, gap(block, lift));
  const visible = read(split), hidden = read(atomic), missing = read(lost);
  assert.equal(visible.outcome, 'returned');
  assert.equal(visible.findings.conflict, 'yes');
  assert.equal(hidden.outcome, 'steady');
  assert.equal(hidden.findings.conflict, 'no');
  assert.equal(missing.outcome, 'uncertain');
  assert.equal(missing.findings.conflict, 'unknown');
  assert.deepEqual(missing.gaps, [1]);
  assert.deepEqual(missing.changes, []);
  assert.equal(hidden.receipt, missing.receipt);
  assert.equal(visible.receipt, missing.receipt);
  assert.deepEqual(visible.changes, [
    { at: 1, kind: 'commit', change: 'verdict', before: 'supported', after: 'conflict',
      added: [block], withdrawn: [] },
    { at: 2, kind: 'commit', change: 'verdict', before: 'conflict', after: 'supported',
      added: [], withdrawn: [{ id: block, by: lift }] },
  ]);
  assert(!JSON.stringify(visible).includes('Private'));
  assert.throws(() => verifyBrief(decisionBrief(atomic, 'ship', interval(atomic)),
    lost, 'ship', interval(lost)));
});

test('cite relevant net changes, including signed alternative paths, in original ID order', () => {
  const { lab, desk, saved } = fixture();
  const ids = Array.from({ length: 10 }, () => lab.assert('passed', 'OK'));
  const open = commit(...ids);
  const update = commit(lab.retract(ids[1], 'Old'), lab.retract(ids[9], 'Old'),
    lab.assert('!manual', 'No waiver'), desk.assert('ignored', 'Internal'));
  const active = desk.assert('blocked', 'Notice');
  const brief = desk.assert('blocked', 'Duplicate');
  const block = gap(active, brief, desk.retract(brief, 'Duplicate removed'));
  const more = gap(desk.assert('ignored', 'Second note'));
  const end = commit(desk.retract(active, 'Cleared'));
  const result = read(saved(open, update, block, more, end));
  assert.equal(result.outcome, 'returned');
  assert.equal(result.steps, 4);
  assert.deepEqual(result.gaps, [2, 3]);
  assert.equal(result.first, 1);
  assert.equal(result.first_verdict, 2);
  assert.equal(result.last_verdict, 4);
  assert.deepEqual(result.changes[0], {
    at: 1, kind: 'commit', change: 'evidence', before: 'supported', after: 'supported',
    added: ['lab:13'],
    withdrawn: [{ id: 'lab:10', by: 'lab:12' }, { id: 'lab:2', by: 'lab:11' }],
  });
  assert.deepEqual(result.changes[1].added, [active]);
  assert.equal(result.changes[1].kind, 'gap');
  assert.equal(result.changes[2].before, 'conflict');
});

test('later verdict notices use adjacent decisions even when middle steps are omitted', () => {
  const { lab, desk, saved } = fixture();
  const first = lab.assert('passed', 'OK');
  const blocker = desk.assert('blocked', 'Review needed');
  const journal = saved(commit(first), commit(blocker), commit(lab.retract(first, 'Wrong attempt')),
    gap(desk.retract(blocker, 'Release hold')));
  const result = read(journal);
  assert.equal(result.outcome, 'changed');
  assert.deepEqual(result.changes.map(row => row.at), [1, 3]);
  assert.equal(result.changes[1].before, 'refuted');
  assert.equal(result.after, 'unknown');
  const retry = read(journal, 'ship', 4);
  assert.equal(retry.outcome, 'steady');
  assert.equal(retry.first, null);
  assert.equal(retry.first_verdict, null);
  assert.equal(retry.last_verdict, null);
  assert.equal(retry.steps, 0);
});

test('input goals named constructor distinguish evidence replacement and gaps', () => {
  const { constructor: writer, saved } = fixture({
    name: 'intake', sources: { constructor: ['constructor', 'ignored'] }, rules: [],
  });
  const begin = commit(writer.assert('constructor', 'Original'));
  const ignored = commit(writer.assert('ignored', 'Skipped'));
  const another = commit(writer.assert('constructor', 'Repeated'));
  const changed = read(saved(begin, ignored, another), 'constructor');
  assert.equal(changed.outcome, 'evidence');
  assert.equal(changed.first, 2);
  assert.deepEqual(changed.changes[0].added, ['constructor:3']);
  const result = read(saved(begin, ignored, another, gap(writer.assert('ignored', 'Last'))),
    'constructor');
  assert.equal(result.outcome, 'uncertain');
  assert.equal(result.first_verdict, null);
  assert.equal(result.findings.evidence_only, 'yes');
});

test('reject substitutions, malformed bytes and alternate encodings before returning local data', () => {
  const { lab, desk, saved } = fixture();
  const opening = commit(lab.assert('passed', 'Build'));
  const hold = desk.assert('blocked', 'Alert');
  const journal = saved(opening, gap(hold), commit(desk.retract(hold, 'Cleared')));
  const scope = interval(journal);
  const bytes = decisionBrief(journal, 'ship', scope);
  const verify = data => verifyBrief(data, journal, 'ship', scope);
  const result = verify(bytes);
  for (const edit of [
    row => row.gaps.pop(),
    row => { row.changes[0].added[0] = 'lab:1'; },
    row => { row.changes[1].withdrawn[0].by = 'desk:1'; },
    row => { row.receipt = journal.snapshot; },
    row => { row.first = true; },
    row => { row.outcome = 'steady'; },
    row => { row.detail = 'unchecked'; },
  ]) {
    const copy = structuredClone(result);
    edit(copy);
    assert.throws(() => verify(Buffer.from(encode(copy))));
  }
  for (const value of [
    bytes.toString(), new Uint16Array(4), {}, Buffer.alloc(0), Buffer.alloc(1024 * 1024 + 1),
    bytes.subarray(1), Buffer.concat([bytes, Buffer.from('\n')]), Buffer.from(JSON.stringify(result)),
    Buffer.from('{"goal":"ship",' + bytes.toString().slice(1)),
  ]) assert.throws(() => verify(value));
  result.changes.length = 0;
  assert.equal(verify(bytes).changes.length, 2);
});

test('require exact host context, own pin values and a checked Journal', () => {
  const { lab, saved } = fixture();
  const journal = saved(commit(lab.assert('passed', 'Build')));
  const scope = interval(journal, 0);
  const bytes = decisionBrief(journal, 'ship', scope);
  assert.throws(() => verifyBrief(bytes, journal, 'ship', interval(journal, 1)));
  assert.throws(() => verifyBrief(bytes, journal, 'passed', scope));
  let accessed = false;
  const getter = { get since() { accessed = true; return scope.since; }, target: scope.target };
  for (const args of [
    null, [], {}, { since: scope.since }, { target: scope.target }, { ...scope, since: null },
    { ...scope, since: 'a'.repeat(64) }, { ...scope, target: scope.since }, getter,
    { ...scope, strategy: 'batch' }, { ...scope, [Symbol()]: 1 }, Object.create(scope),
  ]) {
    assert.throws(() => decisionBrief(journal, 'ship', args));
    assert.throws(() => verifyBrief(bytes, journal, 'ship', args));
  }
  assert.equal(accessed, false);
  for (const goal of ['!ship', 'missing', ['ship'], null]) {
    assert.throws(() => decisionBrief(journal, goal, scope));
  }
  assert.throws(() => decisionBrief(Object.create(Journal.prototype), 'ship', scope));
  assert.throws(() => decisionBrief(journal, 'ship', scope, false));
  assert.throws(() => verifyBrief(bytes, journal, 'ship', scope, true));
});
