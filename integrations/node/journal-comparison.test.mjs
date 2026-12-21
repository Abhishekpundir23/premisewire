import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { compareJournals, verifyComparison } from './journal-comparison.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'release',
  sources: { lab: ['tested', 'manual', 'offline'], desk: ['blocked', 'ping'] },
  rules: [
    { id: 'ship', head: 'ready', body: ['passed'] },
    { id: 'hold', head: '!ready', body: ['!gate'] },
    { id: 'check', head: 'passed', body: ['tested'] },
    { id: 'fallback', head: 'passed', body: ['manual', 'offline'] },
    { id: 'gate', head: '!gate', body: ['blocked'] },
  ],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const pins = (left, right) => ({ left_target: left.pin, right_target: right.pin });
const bytes = value => Buffer.from(encode(value));
const none = { count: 0, first: null };
const same = { result: 'same', first: null };

function fixture(input = policy) {
  const root = new Journal({ policy: input, receiver: 'origin' });
  const writers = Object.fromEntries(Object.keys(input.sources).map(agent =>
    [agent, new Writer({ agent, policy: root.policyId, sources: input.sources })]));
  function save(receiver, ...boundaries) {
    const ids = new Set(boundaries.flatMap(group => group.events));
    const events = Object.values(writers).flatMap(writer => writer.packet().events)
      .filter(event => ids.has(event.agent + ':' + event.seq));
    return new Journal({ policy: input, receiver, events, boundaries });
  }
  return { ...writers, save };
}

function read(left, right, goal = 'ready') {
  const options = pins(left, right);
  const row = compareJournals(left, right, goal, options);
  assert.deepEqual(verifyComparison(new Uint8Array(bytes(row)), left, right, goal, options), row);
  for (const [key, journal] of [['left', left], ['right', right]]) {
    const receipt = new Watch(journal, [goal]).receipt(goal);
    assert.equal(row[key].receipt, createHash('sha256').update(bytes(receipt)).digest('hex'));
  }
  return row;
}

test('two empty histories can share a canonical policy despite different declaration order', () => {
  const left = new Journal({ policy, receiver: 'one' });
  const right = new Journal({ policy: { ...policy, rules: policy.rules.toReversed() }, receiver: 'two' });
  const result = read(left, right);
  assert.notEqual(left.pin, right.pin);
  assert.deepEqual(result, {
    format: 'premisewire/journal-comparison/1', policy: left.policyId, goal: 'ready',
    left: { receiver: 'one', target: left.pin, after: 'unknown', steps: 0, events: 0,
      receipt: result.left.receipt, gaps: [] },
    right: { receiver: 'two', target: right.pin, after: 'unknown', steps: 0, events: 0,
      receipt: result.left.receipt, gaps: [] },
    publication: null, records: { left_only: none, right_only: none, forks: none },
    evidence: same, verdict: same,
  });
});

test('a recovered failure can have the same receipt as one atomic save or a gap', () => {
  const { lab, desk, save } = fixture();
  const pass = commit(lab.assert('tested', 'Private test'));
  const fail = desk.assert('blocked', 'Private hold');
  const clear = desk.retract(fail, 'Private correction');
  const split = save('split', pass, commit(fail), commit(clear));
  const atomic = save('atomic', pass, commit(fail, clear));
  const lost = save('lost', pass, gap(fail, clear));
  const result = read(split, atomic);
  assert.equal(result.left.receipt, result.right.receipt);
  assert.deepEqual(result.records, { left_only: none, right_only: none, forks: none });
  assert.deepEqual(result.publication, { at: 2, left: commit(fail), right: commit(fail, clear) });
  assert.deepEqual(result.verdict, { result: 'different', first: {
    index: 2, left: { at: 2, kind: 'commit', before: 'supported', after: 'conflict',
      added: [fail], withdrawn: [] }, right: null,
  } });
  assert.deepEqual(result.evidence, result.verdict);
  assert(!encode(result).includes('Private'));
  const unknown = read(lost, split);
  assert.deepEqual(unknown.left.gaps, [2]);
  assert.deepEqual(unknown.verdict, { result: 'uncertain',
    first: { index: 2, left: null, right: result.verdict.first.left } });
  const hidden = read(atomic, lost);
  assert.deepEqual(hidden.publication, { at: 2, left: commit(fail, clear), right: gap(fail, clear) });
  assert.deepEqual(hidden.evidence, { result: 'uncertain', first: null });
  assert.deepEqual(read(lost, lost).verdict, hidden.evidence);
});

test('gaps preserve conclusive endpoint differences for each dimension separately', () => {
  const { lab, desk, save } = fixture();
  const pass = commit(lab.assert('tested', 'Passed'));
  const extra = gap(lab.assert('!manual', 'No manual approval'));
  const stopped = gap(desk.assert('blocked', 'Notice'));
  const left = save('review', pass);
  const before = read(left, save('review', pass, extra));
  assert.equal(before.evidence.result, 'different');
  assert.deepEqual(before.verdict, { result: 'uncertain', first: null });
  assert.deepEqual(before.publication, { at: 2, left: null, right: extra });
  const after = read(left, save('review', pass, extra, stopped));
  assert.deepEqual(after.right.gaps, [2, 3]);
  assert.equal(after.evidence.result, 'different');
  assert.equal(after.verdict.result, 'different');
  assert.deepEqual(after.evidence.first.right.added, ['lab:2']);
  assert.deepEqual(after.verdict.first, { index: 2, left: null,
    right: { at: 3, kind: 'gap', before: 'supported', after: 'conflict',
      added: ['desk:1'], withdrawn: [] } });
});

test('compare change ordinals independently of unrelated saves and inactive rule inputs', () => {
  const { lab, desk, save } = fixture();
  const alt = commit(lab.assert('!manual', 'Inactive path'), desk.assert('ping', 'Unrelated'));
  const pass = commit(lab.assert('tested', 'Passed'));
  const fail = commit(desk.assert('blocked', 'Hold'));
  const loss = commit(lab.retract('lab:2', 'Reassigned'));
  const shared = save('one', alt, pass, fail, loss);
  const other = save('two', commit('desk:1'), commit('lab:1'), pass, loss, fail);
  const result = read(shared, other);
  assert.equal(result.left.receipt, result.right.receipt);
  assert.deepEqual(result.evidence.first, {
    index: 3,
    left: { at: 3, kind: 'commit', before: 'supported', after: 'conflict',
      added: ['desk:2'], withdrawn: [] },
    right: { at: 4, kind: 'commit', before: 'supported', after: 'unknown',
      added: [], withdrawn: [{ id: 'lab:2', by: 'lab:3' }] },
  });
  assert.deepEqual(result.verdict.first, { ...result.evidence.first, index: 2 });
  const shifted = save('three', commit('desk:1'), commit('lab:1'), pass, fail, loss);
  assert.deepEqual(read(shared, shifted).evidence, same);
  assert.deepEqual(read(shared, shifted).verdict, same);
});

test('record forks include changed predecessors while evidence ignores them and withdrawal labels', () => {
  function version(name, note, value, proof, reason) {
    const { lab, save } = fixture();
    const tick = lab.assert('manual', note);
    const skip = commit(tick, lab.retract(tick, 'Same group'));
    const id = lab.assert(value, proof);
    return save(name, skip, commit(id), commit(lab.retract(id, reason)));
  }
  const left = version('a', 'Earlier', 'tested', 'Passed', 'Wrong build');
  const right = version('b', 'Later', 'tested', 'Passed', 'Another assembly');
  const result = read(left, right);
  assert.deepEqual(result.records.forks, { count: 4, first: 'lab:1' });
  assert.equal(result.publication, null);
  assert.deepEqual(result.evidence, same);
  assert.deepEqual(result.verdict, same);
  for (const [value, proof] of [['tested', 'Other proof'], ['manual', 'Passed']]) {
    const fork = read(left, version('a', 'Earlier', value, proof, 'Wrong build'));
    assert.deepEqual(fork.records.forks, { count: 2, first: 'lab:3' });
    assert.equal(fork.left.receipt, fork.right.receipt);
    assert.equal(fork.evidence.result, 'different');
    assert.equal(fork.evidence.first.index, 1);
    assert.equal(fork.evidence.first.left.at, 2);
    assert.equal(fork.verdict.result, value === 'tested' ? 'same' : 'different');
  }
});

test('record counts use numeric sequences and citations use lexical IDs', () => {
  const { lab, desk, save } = fixture();
  const ids = Array.from({ length: 11 }, () => lab.assert('tested', 'Passed'));
  const pings = Array.from({ length: 10 }, () => desk.assert('ping', 'Heartbeat'));
  const left = save('one', commit(ids[0]), commit(...ids.slice(1)));
  const right = save('two', commit(ids[0]), commit(...pings));
  const row = read(left, right);
  assert.deepEqual(row.records, {
    left_only: { count: 10, first: 'lab:2' },
    right_only: { count: 10, first: 'desk:1' }, forks: none,
  });
  assert.deepEqual(row.evidence.first.left.added, ids.slice(1).sort());
  assert.deepEqual(row.publication.left.events, ids.slice(1));
  assert.deepEqual(row.verdict, same);
  const cuts = [lab.retract(ids[1], 'Prior result'), lab.retract(ids[9], 'Later result')];
  const diff = read(save('one', commit(...ids), commit(...cuts)), save('two', commit(...ids)));
  assert.deepEqual(diff.evidence.first.left.withdrawn, [
    { id: 'lab:10', by: 'lab:13' }, { id: 'lab:2', by: 'lab:12' },
  ]);
  const both = save('all', commit(...ids), commit(...pings));
  assert.deepEqual(read(both, save('empty')).records.left_only, { count: 21, first: 'desk:1' });
});

test('a goal and writer named constructor ignore irrelevant records and changed withdrawal IDs', () => {
  function version(delay) {
    const { constructor: writer, save } = fixture({
      name: 'intake', sources: { constructor: ['constructor', 'ping'] }, rules: [],
    });
    const initial = writer.assert('constructor', 'Observation');
    const groups = [commit(initial)];
    if (delay) groups.push(commit(writer.assert('ping', 'Shift next ID')));
    return save('host', ...groups, commit(writer.retract(initial, 'Invalidated')));
  }
  const row = read(version(false), version(true), 'constructor');
  assert.deepEqual(row.evidence, same);
  assert.deepEqual(row.verdict, same);
  assert.deepEqual(row.records.forks, { count: 1, first: 'constructor:2' });
  assert.deepEqual(row.records.right_only, { count: 1, first: 'constructor:3' });
});

test('reject changed messages, duplicate keys, noncanonical bytes and wrong context', () => {
  const { lab, desk, save } = fixture();
  const pass = commit(lab.assert('tested', 'Internal proof'));
  const fail = gap(desk.assert('blocked', 'Internal hold'));
  const left = save('alpha', pass), right = save('beta', pass, fail);
  const options = pins(left, right);
  const result = read(left, right);
  const wire = bytes(result);
  const verify = data => verifyComparison(data, left, right, 'ready', options);
  assert.throws(() => verifyComparison(wire, right, left, 'ready', pins(right, left)));
  assert.throws(() => verifyComparison(wire, left, right, 'passed', options));
  for (const edit of [
    row => row.right.gaps.pop(),
    row => { row.records.right_only.count = true; },
    row => { row.verdict.first.right.at = 1; },
    row => { row.evidence.result = 'same'; },
    row => { row.publication = null; },
    row => { row.left.target = right.pin; },
    row => { row.right.receipt = left.snapshot; },
  ]) {
    const copy = structuredClone(result);
    edit(copy);
    assert.throws(() => verify(bytes(copy)));
  }
  for (const data of [
    wire.toString(), new Uint16Array(4), Buffer.alloc(1024 * 1024 + 1), wire.subarray(1),
    Buffer.from('{"goal":"ready",' + wire.toString().slice(1)),
    Buffer.concat([wire, Buffer.from('\n')]), Buffer.from(JSON.stringify(result)),
  ]) assert.throws(() => verify(data));
  const copy = verify(wire);
  copy.publication.right.events.pop();
  copy.verdict.first.right.added.pop();
  assert.deepEqual(verify(wire), result);
});

test('require exact host pins for checked journals under one policy and a declared unsigned goal', () => {
  const { lab, save } = fixture();
  const left = save('alpha', commit(lab.assert('tested', 'Original')));
  const right = save('beta');
  const options = pins(left, right), wire = bytes(read(left, right));
  let accessed = false;
  const getter = { get left_target() { accessed = true; return left.pin; }, right_target: right.pin };
  for (const invalid of [
    null, [], {}, { left_target: left.pin }, { ...options, left_target: left.pins[0] },
    { ...options, right_target: '0'.repeat(64) }, pins(right, left), getter, Object.create(options),
    { ...options, [Symbol()]: 1 }, { ...options, since: left.pin },
  ]) {
    assert.throws(() => compareJournals(left, right, 'ready', invalid));
    assert.throws(() => verifyComparison(wire, left, right, 'ready', invalid));
  }
  assert.equal(accessed, false);
  const other = new Journal({ policy: { ...policy, name: 'other' }, receiver: 'beta' });
  assert.throws(() => compareJournals(left, other, 'ready', pins(left, other)));
  assert.throws(() => compareJournals(left, Object.create(Journal.prototype), 'ready', options));
  for (const goal of ['!ready', 'missing', ['ready'], null]) {
    assert.throws(() => compareJournals(left, right, goal, options));
  }
  assert.throws(() => compareJournals(left, right, 'ready', options, null));
  assert.throws(() => verifyComparison(wire, left, right, 'ready', options, null));
});
