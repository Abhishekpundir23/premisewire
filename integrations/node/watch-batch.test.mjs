import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Journal } from './journal.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

function fixture(rules) {
  const policy = {
    name: 'dispatch',
    sources: { lab: ['pass', 'approval', 'noise'], audit: ['veto', 'pass'] },
    rules: rules.map(([head, ...body], i) => ({ id: 'r' + i, head, body })).reverse(),
  };
  const root = new Journal({ policy, receiver: 'review' });
  const writer = agent => new Writer({ agent, sources: policy.sources, policy: root.policyId });
  const lab = writer('lab'), audit = writer('audit');
  const boundaries = [];
  const save = (...events) => boundaries.push({ kind: 'commit', events });
  const gap = (...events) => boundaries.push({ kind: 'gap', events });
  const read = () => new Journal({
    policy, receiver: root.receiver, boundaries,
    events: [...lab.packet().events, ...audit.packet().events],
  });
  return { root, read, save, gap, lab, audit };
}

function compare(base, end) {
  const target = end.pin, since = base.pin, goals = base.goals;
  const expected = base.follow(end, { target, strategy: 'incremental' });
  const fresh = new Watch(end, goals);
  for (const goal of goals) {
    const { before, after, findings, evidence_changed, steps } = end.visibility(goal, { since });
    assert.deepEqual(expected.report.answers[goal], { before, after, findings, evidence_changed });
    for (const [i, { change, status }] of steps.entries()) {
      const changes = expected.report.steps[i].changes;
      assert.equal(Object.hasOwn(changes, goal), change !== 'none');
      if (change !== 'none') assert.deepEqual(changes[goal], { change, status });
    }
  }
  function match({ report, watch }) {
    assert.deepEqual(report, expected.report);
    for (const goal of goals) assert.deepEqual(watch.receipt(goal), fresh.receipt(goal));
    assert.equal(watch.pin, target);
  }
  assert.ok(base.plan(end, { target }).potential >= expected.report.work.rules);
  for (const strategy of ['incremental', 'batch', 'auto']) {
    match(Watch.replay(end, goals, { target, since, strategy }));
    for (const cached of [true, false]) {
      const data = end.update({ since, cached });
      const settings = { target, strategy, cache: cached ? end.events : null };
      const result = base.advance(data, settings);
      match(result);
      const retry = result.watch.advance(data, settings);
      assert.equal(retry.watch, result.watch);
      assert.deepEqual(retry.report.work, { rules: 0, hashed: 0 });
      assert.deepEqual(retry.report.steps, []);
      assert.throws(() => result.watch.advance(data.subarray(0, -1), settings));
    }
  }
  match(base.follow(end, { target }));
  const batch = base.follow(end, { target, strategy: 'batch' });
  match(batch);
  return batch;
}

const chain = (n, prefix, input) =>
  Array.from({ length: n }, (_, i) => [prefix + i, i ? prefix + (i - 1) : input]);

test('the frozen selector checks all three inequalities including exact equality', () => {
  const { root, lab, save, gap, read } = fixture([
    ...chain(8, 'a', 'pass'), ...chain(8, 'b', 'approval'), ['other', 'approval'],
  ]);
  const select = (goals, end) => new Watch(root, goals).plan(end, { target: end.pin });
  for (let i = 0; i < 7; i++) save(lab.assert('pass', 'Result ' + i));
  const opening = read();
  assert.deepEqual(select(['a7'], opening),
    { strategy: 'incremental', publications: 7, rules: 8, potential: 56 });
  const temporary = lab.assert('!pass', 'Hold');
  gap(temporary, lab.retract(temporary, 'Wrong order'));
  const end = read();
  const both = ['a7', 'b7'];
  assert.deepEqual(select(both, end), { strategy: 'batch', publications: 8, rules: 16, potential: 64 });
  assert.deepEqual(select([...both, 'other'], end),
    { strategy: 'incremental', publications: 8, rules: 17, potential: 64 });
  const { report } = compare(new Watch(root, both), end);
  assert.deepEqual(report.work, { rules: 8, hashed: 8 });
  assert.equal(report.answers.a7.findings.conflict, 'unknown');
  assert.deepEqual(report.steps.at(-1).changes, {});
  save(lab.assert('noise', 'Irrelevant note'));
  assert.deepEqual(select(['a7'], read()),
    { strategy: 'incremental', publications: 9, rules: 8, potential: 64 });
});

test('count shared and opposing paths once, even when a group changes only evidence', () => {
  const { root, audit, lab, save, read } = fixture([
    ['signed', 'pass'], ['!signed', 'veto'], ['x', 'signed'], ['y', 'signed'],
    ['go', 'x', 'y'], ['!go', 'approval'], ['hidden', 'pass'],
  ]);
  const first = audit.assert('pass', 'First proof');
  save(first, lab.assert('pass', 'Second proof'));
  const base = new Watch(read(), ['go', 'x', 'signed']);
  // Both signs of the parent are reachable. The hidden head is outside the watch.
  save(audit.retract(first, 'Duplicate'));
  const swapped = lab.assert('pass', 'Third proof');
  save(swapped, lab.retract('lab:1', 'Old proof'));
  save(lab.retract(swapped, 'Outdated'), audit.assert('veto', 'Stop'));
  save(lab.assert('approval', 'Appeal'));
  const end = read();
  assert.deepEqual(base.plan(end, { target: end.pin }),
    { strategy: 'incremental', publications: 4, rules: 6, potential: 20 });
  const { report } = compare(base, end);
  assert.equal(report.work.rules, 8);
  assert.equal(report.steps[1].changes.go.change, 'evidence');
  assert.equal(report.answers.go.after, 'refuted');
  assert.equal(base.journal.events.length, 2);
  assert.equal(new Watch(root, ['pass']).plan(end, { target: end.pin }).rules, 0);
});

test('conflict blocks either sign, batch continuation updates downstream goals after a gap', () => {
  const { audit, lab, save, gap, read } = fixture([
    ['verified', 'pass'], ['!verified', 'veto'], ['ready', 'verified'],
    ['hold', '!verified'], ['!hold', 'verified'], ['send', 'ready', '!hold'],
    ['constructor', 'send'], ['!constructor', 'hold'],
  ]);
  const proof = lab.assert('pass', 'First verdict');
  const hold = audit.assert('veto', 'New issue');
  save(proof, hold);
  const base = new Watch(read(), ['verified', 'ready', 'hold', 'send', 'constructor']);
  save(audit.retract(hold, 'Cleared'));
  const opposite = audit.assert('!pass', 'Incorrect');
  save(opposite);
  gap(lab.retract(proof, 'Old'), lab.assert('noise', 'Note'));
  save(audit.retract(opposite, 'Duplicate'));
  save(lab.assert('pass', 'New'));
  save(audit.assert('veto', 'Hold again'));
  save(lab.assert('pass', 'Extra evidence'));
  save(audit.retract('audit:5', 'Cleared again'));
  const end = read();
  assert.equal(base.plan(end, { target: end.pin }).strategy, 'batch');
  const result = compare(base, end);
  assert.equal(result.report.answers.verified.before, 'conflict');
  assert.equal(result.report.answers.hold.before, 'unknown');
  assert.equal(result.report.answers.constructor.after, 'supported');
  assert.equal(result.report.complete, false);
  save(audit.assert('veto', 'Real issue'));
  const last = read();
  const continued = compare(result.watch, last);
  assert.equal(continued.report.complete, true);
  assert.equal(continued.report.answers.verified.after, 'conflict');
  assert.equal(continued.report.answers.send.after, 'unknown');
  assert.equal(base.receipt('verified').status, 'conflict');
});

test('support and rule counts survive the maximum 2,048 publications', () => {
  const { root, lab, save, read } = fixture(chain(124, 'stage', 'pass'));
  for (let i = 0; i < 1024; i++) {
    const id = lab.assert('pass', 'Yes');
    save(id);
    save(lab.retract(id, 'Withdraw'));
  }
  const end = read();
  const view = new Watch(root, ['stage123']);
  const target = end.pin;
  assert.deepEqual(view.plan(end, { target }),
    { strategy: 'batch', rules: 124, publications: 2048, potential: 124 * 2048 });
  const auto = view.follow(end, { target });
  const stepwise = view.follow(end, { target, strategy: 'incremental' });
  assert.deepEqual(auto.report, stepwise.report);
  assert.deepEqual(auto.report.work, { rules: 124 * 2048, hashed: 1024 });
  assert.equal(auto.report.answers.stage123.findings.returned, 'yes');
  assert.equal(auto.report.steps.at(-2).changes.stage123.status, 'supported');
  assert.deepEqual(auto.watch.receipt('stage123'), view.receipt('stage123'));
});

test('strategy and plan inputs are strict, including failed updates and retries', () => {
  const { root, lab, save, read } = fixture([]);
  save(lab.assert('pass', 'Ready'));
  const end = read(), target = end.pin, data = end.update();
  const view = new Watch(root, ['pass']);
  const other = new Journal({ policy: root.policy, receiver: 'other' });
  for (const strategy of ['automatic', '', 'BATCH', undefined, null, 0, false, ['auto'], {}]) {
    const options = { target, strategy };
    assert.throws(() => view.advance(data, options));
    assert.throws(() => view.follow(end, options));
    assert.throws(() => Watch.replay(end, ['pass'], options));
  }
  for (const option of [{ target, strategy: 'auto' }, { target, cache: null }, { target: root.pin },
      {}, { target, since: null }, target, undefined]) assert.throws(() => view.plan(end, option));
  let called = false;
  assert.throws(() => view.advance(data, { target, get strategy() { called = true; } }));
  assert.equal(called, false);
  assert.throws(() => view.advance(data, { target, strategy: 'batch', since: root.pin }));
  assert.throws(() => view.advance(data.subarray(0, -1), { target, strategy: 'batch' }));
  assert.throws(() => view.plan(other, { target: other.pin }));
  assert.throws(() => view.plan(Object.create(Journal.prototype), { target }));
  assert.throws(() => view.plan(end, { target }, true));
  const { watch } = compare(view, end);
  assert.deepEqual(watch.plan(end, { target }),
    { strategy: 'incremental', publications: 0, rules: 0, potential: 0 });
  assert.throws(() => watch.plan(root, { target: root.pin }));
  assert.throws(() => watch.advance(data, { target, strategy: 'both' }));
  assert.equal(view.receipt('pass').status, 'unknown');
});
