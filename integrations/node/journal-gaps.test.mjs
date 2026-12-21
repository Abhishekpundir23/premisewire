import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { compareJournals } from './journal-comparison.mjs';
import { analyzeGaps, verifyGapAnalysis } from './journal-gaps.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'checkout',
  sources: { runner: ['pass', 'tick'], board: ['hold', 'waiver'] },
  rules: [
    { id: 'allow', head: 'ready', body: ['pass'] },
    { id: 'stop', head: '!ready', body: ['!clear'] },
    { id: 'block', head: '!clear', body: ['hold'] },
    { id: 'override', head: 'clear', body: ['waiver'] },
  ],
};
const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const pins = (left, right) => ({ left_target: left.pin, right_target: right.pin });
const packet = row => Buffer.from(encode(row));
const same = { result: 'same', left: 1, right: 1, shared: 1 };
const different = { ...same, result: 'different', shared: 0 };
const capped = { result: 'uncertain', left: null, right: null, shared: null };

function fixture() {
  const root = new Journal({ policy, receiver: 'source' });
  const writers = Object.fromEntries(Object.keys(policy.sources).map(agent =>
    [agent, new Writer({ agent, policy: root.policyId, sources: policy.sources })]));
  function save(receiver, ...boundaries) {
    const ids = new Set(boundaries.flatMap(group => group.events));
    const events = Object.values(writers).flatMap(writer => writer.packet().events)
      .filter(event => ids.has(event.agent + ':' + event.seq));
    return new Journal({ policy, receiver, events, boundaries });
  }
  return { ...writers, save };
}

function read(left, right, goal = 'ready') {
  const options = pins(left, right);
  const row = analyzeGaps(left, right, goal, options);
  assert.deepEqual(row.observed, compareJournals(left, right, goal, options));
  assert.deepEqual(verifyGapAnalysis(new Uint8Array(packet(row)), left, right, goal, options), row);
  return row;
}

test('empty and irrelevant gaps keep observations separate from invariant decisions', () => {
  const { runner, save } = fixture();
  const empty = save('desk');
  const clean = read(empty, empty);
  assert.deepEqual(clean, {
    format: 'premisewire/journal-gaps/1', observed: clean.observed, limit: 256,
    schedules: { left: 1, right: 1 }, evidence: same, verdict: same,
  });
  const ticks = Array.from({ length: 14 }, () => runner.assert('tick', 'Private heartbeat'));
  const lost = save('desk', gap(...ticks, runner.retract(ticks[1], 'Ignore')));
  const result = read(lost, empty);
  assert.deepEqual(result.schedules, { left: 1, right: 1 });
  assert.deepEqual(result.evidence, same);
  assert.deepEqual(result.verdict, same);
  assert.equal(result.observed.verdict.result, 'uncertain');
  assert.deepEqual(result.observed.left.gaps, [1]);
  assert(!encode(result).includes('Private'));
  assert.deepEqual(read(lost, empty, 'tick').schedules, { left: null, right: 1 });
});

test('the same incomplete journal on two desks leaves two independently possible histories', () => {
  const { board, save } = fixture();
  const hold = board.assert('hold', 'Suspected regression');
  const drop = board.retract(hold, 'Wrong build');
  const lost = save('qa', gap(hold, drop));
  const atomic = save('qa', commit(hold, drop));
  const split = save('qa', commit(hold), commit(drop));
  const unknown = read(lost, lost);
  assert.deepEqual(unknown.schedules, { left: 2, right: 2 });
  for (const axis of ['evidence', 'verdict']) {
    assert.deepEqual(unknown[axis], { result: 'uncertain', left: 2, right: 2, shared: 2 });
    assert.deepEqual(read(atomic, split)[axis], different);
    assert.deepEqual(read(lost, split)[axis], { ...unknown[axis], right: 1, shared: 1 });
  }
  // A recorded withdrawal happens strictly after the recorded assertion.
  const fixed = save('desk', gap(hold), gap(drop));
  const certain = read(fixed, atomic);
  assert.equal(certain.observed.verdict.result, 'uncertain');
  assert.deepEqual(certain.verdict, different);
  assert.deepEqual(certain.evidence, different);
});

test('writer order permits ties and arbitrary placement of an independent writer', () => {
  const { runner, board, save } = fixture();
  const pass = runner.assert('pass', 'Done');
  const tick = runner.assert('tick', 'Ignore');
  const drop = runner.retract(pass, 'New build');
  const hold = board.assert('hold', 'Delay');
  const a = save('a', gap(hold, pass, tick, drop));
  const b = save('b', commit(pass), commit(tick, drop, hold));
  const row = read(a, b);
  // Three placements of the hold if pass and drop coincide and five if
  // they are separate. The first three all expose just the hold.
  assert.deepEqual(row.schedules, { left: 8, right: 1 });
  assert.deepEqual(row.evidence, { result: 'uncertain', left: 6, right: 1, shared: 1 });
  assert.deepEqual(row.verdict, row.evidence);
  const input = read(a, b, 'pass');
  assert.deepEqual(input.schedules, { left: 2, right: 1 });
  assert.deepEqual(input.verdict, { result: 'uncertain', left: 2, right: 1, shared: 1 });
});

test('multiple gaps compose before deduplicating sequences', () => {
  const { runner, save } = fixture();
  function cycle() {
    const id = runner.assert('pass', 'Passed');
    return gap(id, runner.retract(id, 'Withdraw'));
  }
  const a = save('a', cycle(), cycle());
  const b = save('b');
  const row = read(a, b);
  assert.deepEqual(row.schedules, { left: 4, right: 1 });
  assert.deepEqual(row.evidence, { result: 'uncertain', left: 4, right: 1, shared: 1 });
  // The two ways of seeing just one cycle have different assertion IDs.
  assert.deepEqual(row.verdict, { result: 'uncertain', left: 3, right: 1, shared: 1 });
});

test('conflicted inputs satisfy neither sign and a withdrawal can reverse that', () => {
  const { board, save } = fixture();
  const hold = board.assert('hold', 'Blocked');
  const waiver = board.assert('waiver', 'Cleared');
  const withdraw = board.retract(waiver, 'No waiver');
  const a = save('a', commit(hold), gap(waiver, withdraw));
  const b = save('b', commit(hold), commit(waiver), commit(withdraw));
  const result = read(a, b);
  assert.deepEqual(result.verdict, { result: 'uncertain', left: 2, right: 1, shared: 1 });
  assert.equal(result.observed.verdict.first.right.after, 'unknown');
  assert.equal(result.observed.left.after, 'refuted');
  const changed = save('c', gap(hold, waiver), commit(withdraw));
  assert.deepEqual(read(a, changed).verdict, { result: 'uncertain', left: 2, right: 2, shared: 2 });
});

test('transient content differences survive retraction and withdrawal IDs are excluded', () => {
  function variant(text, delay) {
    const { runner, save } = fixture();
    const id = runner.assert('!pass', text);
    const skipped = delay ? [commit(runner.assert('tick', 'Progress'))] : [];
    return save('qa', gap(id), ...skipped, gap(runner.retract(id, 'New evidence')));
  }
  const a = variant('First', false);
  const b = variant('First', true);
  const c = variant('Second', false);
  assert.deepEqual(read(a, b).evidence, same);
  const differentProof = read(a, c);
  assert.deepEqual(differentProof.evidence, different);
  assert.deepEqual(differentProof.verdict, same);
  assert.equal(differentProof.observed.evidence.result, 'uncertain');
  assert.equal(differentProof.observed.evidence.first.index, 1);
});

test('the cap counts projected schedules across the desk before merging identical verdicts', () => {
  const { runner, save } = fixture();
  const ids = Array.from({ length: 18 }, () => runner.assert('pass', 'Confirmed'));
  const nine = ids.slice(0, 9);
  const a = save('a', gap(...nine));
  const b = save('b', commit(...nine));
  const exact = read(a, b);
  assert.deepEqual(exact.schedules, { left: 256, right: 1 });
  assert.deepEqual(exact.verdict, same);
  assert.deepEqual(exact.evidence, { result: 'uncertain', left: 256, right: 1, shared: 1 });

  const pairs = Array.from({ length: 9 }, (_, i) => gap(...ids.slice(2 * i, 2 * i + 2)));
  const many = save('many', ...pairs);
  const full = save('full', commit(...ids));
  const row = read(many, full);
  assert.deepEqual(row.schedules, { left: null, right: 1 });
  assert.deepEqual(row.verdict, capped);
  assert.deepEqual(row.evidence, capped);
  const side = read(a, many);
  assert.deepEqual(side.schedules, { left: 256, right: null });
  assert.deepEqual(side.verdict, capped);
  assert.deepEqual(side.evidence, { ...capped, result: 'different' });
  const huge = read(save('one', gap(...ids)), save('empty'));
  assert.deepEqual(huge.verdict, { ...capped, result: 'different' });
  assert.deepEqual(read(many, many).schedules, { left: null, right: null });
});

test('reject edited inferences, changed observations, noncanonical bytes and untrusted scope', () => {
  const { runner, save } = fixture();
  const id = runner.assert('pass', 'Passed');
  const left = save('a', gap(id)), right = save('b', commit(id));
  const options = pins(left, right);
  const row = read(left, right), wire = packet(row);
  const verify = data => verifyGapAnalysis(data, left, right, 'ready', options);
  for (const edit of [
    x => { x.limit++; }, x => { x.observed.verdict.result = 'same'; },
    x => { x.verdict.shared = true; }, x => { x.evidence.result = 'different'; },
    x => { x.schedules.left = null; }, x => { x.observed.left.gaps.pop(); },
  ]) {
    const altered = structuredClone(row);
    edit(altered);
    assert.throws(() => verify(packet(altered)));
  }
  for (const input of [wire.toString(), Buffer.concat([wire, Buffer.from('\n')]),
    Buffer.alloc(1024 * 1024 + 1), new Uint16Array(5), Buffer.from(JSON.stringify(row)),
    Buffer.from('{"limit":256,' + wire.toString().slice(1))]) assert.throws(() => verify(input));
  assert.throws(() => verifyGapAnalysis(wire, right, left, 'ready', pins(right, left)));
  assert.throws(() => verifyGapAnalysis(wire, left, right, 'ready', options, 1));
  assert.throws(() => analyzeGaps(left, right, 'ready', { ...options, limit: 1 }));
  assert.throws(() => analyzeGaps(left, right, 'ready', pins(right, left)));
  assert.throws(() => analyzeGaps(left, right, 'ready', options, 1));
  assert.throws(() => analyzeGaps(left, right, '!ready', options));
  assert.throws(() => analyzeGaps(left, Object.create(Journal.prototype), 'ready', options));
  verify(wire).observed.left.gaps.pop();
  assert.deepEqual(verify(wire), row);
});
