import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Journal } from './journal.mjs';
import { Watch } from './watch.mjs';
import { Writer } from './writer.mjs';

const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const receiver = 'release';
const rule = (head, ...body) => ({ head, body, id: body[0].replace(/^!/, '') });
const policy = {
  name: 'release',
  sources: { lab: ['pass', 'manual', 'ignored'], team: ['approved', 'veto'] },
  // Downstream rules come first. Two paths reach the positive head.
  rules: [
    rule('ready', 'verified', 'approved'), { ...rule('hold', '!verified'), id: 'hold' },
    rule('!verified', 'veto'), rule('verified', 'pass'), rule('verified', 'manual'),
    rule('hidden', 'ignored'),
  ],
};

function setup(policy) {
  const root = new Journal({ policy, receiver });
  const writers = Object.fromEntries(Object.keys(policy.sources).map(agent =>
    [agent, new Writer({ agent, sources: policy.sources, policy: root.policyId })]));
  function at(...boundaries) {
    const ids = new Set(boundaries.flatMap(g => g.events));
    const events = Object.values(writers).flatMap(w => w.packet().events)
      .filter(e => ids.has(e.agent + ':' + e.seq));
    return new Journal({ policy, receiver, events, boundaries });
  }
  return { root, writers, at };
}

function compare(base, target, cached = false) {
  const since = base.pin;
  const frame = target.update({ since, cached });
  const result = base.advance(frame, { target: target.pin, cache: cached ? target.events : null });
  const { watch, report } = result;
  const rebuilt = new Watch(target, watch.goals);
  const followed = base.follow(target, { target: target.pin });
  const recovered = Watch.replay(target, watch.goals, { since, target: target.pin });
  assert.deepEqual(followed.report, report);
  assert.deepEqual(recovered.report, report);
  assert.equal(watch.pin, target.pin);
  assert.equal(report.format, 'premisewire/watch/1');
  assert.equal(report.since, since);
  assert.equal(report.target, target.pin);
  assert.deepEqual(Object.keys(report.answers), base.goals);
  for (const goal of base.goals) {
    const full = target.visibility(goal, { since });
    const { before, after, findings, evidence_changed } = full;
    assert.deepEqual(report.answers[goal], { before, after, findings, evidence_changed });
    assert.deepEqual(watch.receipt(goal), rebuilt.receipt(goal));
    assert.deepEqual(followed.watch.receipt(goal), rebuilt.receipt(goal));
    assert.deepEqual(recovered.watch.receipt(goal), rebuilt.receipt(goal));
    assert.equal(watch.receipt(goal).status, after);
    assert.equal(report.complete, full.complete);
    assert.equal(report.events, full.events);
    assert.equal(report.steps.length, full.steps.length);
    full.steps.forEach(({ kind, status, events, change }, i) => {
      const step = report.steps[i];
      assert.equal(step.kind, kind);
      assert.deepEqual(step.events, events);
      assert.equal(Object.hasOwn(step.changes, goal), change !== 'none');
      if (change !== 'none') assert.deepEqual(step.changes[goal], { status, change });
    });
  }
  return result;
}

test('Python receipt bytes cover the active assertion, independent of event chain pointers', () => {
  const policyId = '6c23647c0eac1b0f7a507e6b5d4ae9f7efd8482516cd5df5d21a9651f6f70ffd';
  const { root, at, writers: { qa } } = setup({
    name: 'release', sources: { qa: ['tests.pass', 'unused'] },
    rules: [
      { id: 'ship', head: 'ship', body: ['tests.pass'] },
      { id: 'hold', head: '!ship', body: ['!tests.pass'] },
    ],
  });
  const opened = commit(qa.assert('tests.pass', 'yes'));
  const failed = commit(qa.assert('!tests.pass', 'error'));
  const fixed = commit(qa.retract('qa:2', 'wrong build'));
  const { watch, report } = compare(new Watch(root, ['ship']), at(opened, failed, fixed));
  assert.deepEqual(watch.receipt('ship'), {
    format: 'premisewire/receipt/1', goal: 'ship', policy: policyId, status: 'supported',
    facts: { 'qa:1': '67ee57de2f5b41c2778f54bdc13b0df7394efed6354136b548b215d814fa4b86' },
  });
  assert.deepEqual(report.work, { hashed: 2, rules: 6 });
  assert.equal(report.answers.ship.findings.returned, 'yes');
  assert.throws(() => watch.receipt('tests.pass'));
});

test('shared ancestors run once and unchanged intermediate answers stop propagation', () => {
  const { root, at, writers: { lab, team } } = setup(policy);
  const base = new Watch(root, ['verified', 'ready', 'hold']);
  const begin = commit(team.assert('approved', 'Signoff'), lab.assert('pass', 'Lab'),
    lab.assert('manual', 'Tested by hand'));
  const first = compare(base, at(begin));
  assert.deepEqual(first.report.work, { hashed: 3, rules: 5 });
  const second = commit(lab.retract('lab:1', 'Old build'), lab.assert('ignored', 'Private'));
  const next = compare(first.watch, at(begin, second), true);
  assert.deepEqual(next.report.work, { hashed: 0, rules: 3 });
  assert.equal(next.report.steps[0].changes.ready.change, 'evidence');
  assert.deepEqual(Object.keys(next.watch.receipt('ready').facts), ['lab:2', 'team:1']);
  assert.deepEqual(Object.keys(next.watch.receipt('hold').facts), ['lab:2']);

  const veto = commit(team.assert('veto', 'Device check'));
  const last = commit(lab.retract('lab:2', 'Withdrawn'));
  const final = compare(next.watch, at(begin, second, veto, last));
  assert.deepEqual(final.report.work, { hashed: 1, rules: 10 });
  assert.equal(final.report.answers.verified.findings.conflict, 'yes');
  assert.equal(final.report.answers.hold.after, 'supported');
  assert.equal(final.report.steps[0].changes.ready.status, 'unknown');
  assert.equal(final.report.steps[1].changes.ready.change, 'evidence');
});

test('one correction can be exposed, hidden inside a commit, or inside a gap', () => {
  const { at, writers: { lab } } = setup(policy);
  const begin = commit(lab.assert('pass', 'Initial'));
  const base = new Watch(at(begin), ['ready', 'pass']);
  const fail = lab.assert('!pass', '⚠ Wrong result');
  const undo = lab.retract(fail, 'Corrected');
  const more = lab.assert('ignored', 'Later observation');
  const split = at(begin, commit(fail), commit(undo));
  const together = at(begin, commit(fail, undo));
  const lost = at(begin, gap(fail, undo));
  for (const cached of [false, true]) {
    const visible = compare(base, split, cached);
    assert.equal(visible.report.answers.pass.findings.conflict, 'yes');
    assert.equal(visible.report.answers.pass.evidence_changed, false);
    const merged = compare(base, together, cached);
    assert.deepEqual(merged.report.steps[0].changes, {});
    assert.deepEqual(merged.report.work, { hashed: 1, rules: 0 });
    const missing = compare(base, lost, cached);
    assert.equal(missing.report.complete, false);
    assert.equal(missing.report.answers.pass.findings.changed, 'unknown');
    const later = at(begin, gap(fail, undo), commit(more));
    assert.equal(compare(missing.watch, later, cached).report.complete, true);
  }
  assert.throws(() => base.advance(split.update({ since: base.pin }), { target: lost.pin }));
});

test('same-sign replacement changes evidence without recomputing any rules', () => {
  const { at, writers: { lab } } = setup(policy);
  const begin = commit(lab.assert('pass', 'First'));
  const base = new Watch(at(begin), ['ready', 'verified']);
  const ids = [lab.assert('pass', 'Better'), lab.retract('lab:1', 'Old')];
  const confirmed = compare(base, at(begin, commit(...ids)));
  assert.deepEqual(confirmed.report.work, { hashed: 1, rules: 0 });
  assert.deepEqual(Object.keys(confirmed.watch.receipt('verified').facts), ['lab:2']);
  assert.equal(confirmed.report.answers.ready.findings.evidence_only, 'yes');
  assert.equal(confirmed.report.answers.ready.evidence_changed, true);
  const incomplete = compare(base, at(begin, gap(...ids)));
  assert.equal(incomplete.report.answers.ready.findings.evidence_only, 'unknown');
});

test('withdrawals in one fork cannot edit another receipt or its ordering', () => {
  const { writers: { lab }, at } = setup(policy);
  const ids = Array.from({ length: 10 }, (_, i) => lab.assert('pass', 'Check ' + i));
  const opening = commit(...ids);
  const base = new Watch(at(opening), ['pass', 'ready']);
  const old = base.receipt('ready');
  assert.deepEqual(Object.keys(old.facts), ids.toSorted());
  const remove = commit(lab.retract(ids[0], 'Mistake'));
  const replace = commit(lab.assert('pass', 'Retest'));
  const first = compare(base, at(opening, remove)).watch;
  const second = compare(base, at(opening, remove, replace)).watch;
  assert.deepEqual(base.receipt('ready'), old);
  assert.deepEqual(Object.keys(first.receipt('ready').facts), ids.slice(1).sort());
  assert.deepEqual(Object.keys(second.receipt('ready').facts), [...ids.slice(1), 'lab:12'].sort());
});

test('malformed updates cannot partially apply and exact retries retain an opening conflict', () => {
  const { root, at, writers: { lab } } = setup(policy);
  const initial = new Watch(root, ['pass']);
  const later = at(commit(lab.assert('pass', 'First')), commit(lab.assert('!pass', 'Second')));
  for (const cached of [false, true]) {
    const frame = later.update({ cached });
    const options = { target: later.pin, cache: cached ? later.events : null };
    assert.throws(() => initial.advance(frame.subarray(0, -1), options));
    assert.throws(() => initial.advance(frame, { ...options, target: later.snapshot }));
    assert.equal(initial.receipt('pass').status, 'unknown');
    const { watch } = initial.advance(frame, options);
    const { report, watch: retry } = watch.advance(frame, options);
    assert.equal(watch, retry);
    assert.deepEqual(report, compare(watch, later, cached).report);
    assert.equal(report.answers.pass.findings.conflict, 'yes');
    assert.deepEqual(report.work, { hashed: 0, rules: 0 });
    assert.deepEqual(report.steps, []);
    assert.throws(() => watch.advance(frame.subarray(0, -1), options));
    assert.equal(initial.pin, root.pin);
  }
});

test('128 goals, repeated names across namespaces and isolated outputs', () => {
  const keys = ['constructor', ...Array.from({ length: 127 }, (_, i) => 's' + i)];
  const rules = keys.slice(1).map((head, i) => rule(head, keys[i])).reverse();
  const { root, writers, at } = setup({ name: 'chain', sources: { constructor: ['constructor'] }, rules });
  const input = keys.slice();
  const base = new Watch(root, input);
  input.length = 0;
  root.policy.rules.length = 0;
  assert.equal(root.policy.rules.length, 127);
  const later = at(commit(writers.constructor.assert('constructor', '🔐')));
  const { watch, report } = base.advance(later.update(), { target: later.pin });
  assert.equal(watch.goals.length, 128);
  assert.equal(report.work.rules, 127);
  assert.equal(report.answers.constructor.after, 'supported');
  assert.equal(report.steps[0].changes.s126.status, 'supported');
  assert.throws(() => watch.goals.pop());
  report.answers.s126.after = 'unknown';
  report.steps[0].events.pop();
  const row = watch.receipt('s126');
  delete row.facts['constructor:1'];
  assert.equal(watch.receipt('s126').status, 'supported');
  assert.deepEqual(Object.keys(watch.receipt('s126').facts), ['constructor:1']);
  assert.deepEqual(watch.journal.boundaries, [commit('constructor:1')]);
});

test('reject unknown, duplicate and signed goals, cycles and unauthorized dependencies', () => {
  const { root } = setup(policy);
  for (const goals of [null, 'pass', [], ['!pass'], ['hold', 'hold'], ['unknown'], [null],
      ['toString'], Array(1), Array(129).fill('hold')]) assert.throws(() => new Watch(root, goals));
  for (const rules of [[rule('z', 'z')], [rule('p', 'pass', '!pass')], [rule('pass', 'veto')],
      [rule('z', 'other')], [rule('p', 'pass'), rule('q', 'pass')]]) {
    assert.throws(() => new Watch(setup({ ...policy, rules }).root, ['pass']));
  }
});

test('following a checked journal requires the exact old history and independent new pin', () => {
  const { root, at, writers: { lab } } = setup(policy);
  const first = lab.assert('pass', 'Results');
  const second = lab.assert('manual', 'Retest');
  const opening = at(commit(first), commit(second));
  const last = commit(lab.retract(first, 'Old'));
  const target = at(commit(first), commit(second), last);
  const alternate = at(commit(first, second), last);
  const goals = ['pass', 'verified'];
  const watch = new Watch(opening, goals);
  assert.equal(alternate.snapshot, target.snapshot);
  assert.equal(watch.follow(at(commit(first), commit(second)), { target: opening.pin }).watch, watch);
  for (const other of [root, alternate]) {
    assert.throws(() => watch.follow(other, { target: other.pin }));
    assert.throws(() => Watch.replay(other, goals, { target: other.pin, since: opening.pin }));
  }
  const options = { target: target.pin };
  const fake = Object.create(Journal.prototype, {
    pin: { value: target.pin }, pins: { value: target.pins }, events: { value: [] },
  });
  for (const forged of [fake, {}, null, new Proxy(target, {})]) {
    assert.throws(() => watch.follow(forged, options));
    assert.throws(() => Watch.replay(forged, goals, options));
  }
  for (const bad of [target.pin, null, {}, { target: opening.pin }, { target: target.snapshot },
      { ...options, since: undefined }, { ...options, start: opening.pin }]) {
    assert.throws(() => watch.follow(target, bad));
    assert.throws(() => Watch.replay(target, goals, bad));
  }
  const restarted = Watch.replay(target, goals, options);
  assert.deepEqual(restarted.report, new Watch(root, goals).follow(target, options).report);
  assert.equal(restarted.report.since, root.pin);
  assert.equal(watch.pin, opening.pin);
});
