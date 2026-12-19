import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const commit = (...events) => ({ kind: 'commit', events });
const gap = (...events) => ({ kind: 'gap', events });
const receiver = 'desk';
const policy = { name: 'booking', sources: { venue: ['q', 'p'], host: ['p'] }, rules: [] };

function writer(agent, rules = policy) {
  const { policyId } = new Journal({ policy: rules, receiver });
  return new Writer({ policy: policyId, sources: rules.sources, agent });
}

function meeting() {
  const host = writer('host'), venue = writer('venue');
  const confirmed = host.assert('p', 'Opening evidence');
  const closure = venue.assert('!p', '🔒 Closed');
  const correction = venue.retract(closure, 'Wrong room');
  const events = [...venue.packet().events, ...host.packet().events];
  const start = commit(confirmed);
  const after = (...groups) => new Journal({ policy, receiver, events, boundaries: [start, ...groups] });
  return {
    events,
    empty: new Journal({ policy, receiver }),
    base: new Journal({ policy, receiver, events: host.packet().events, boundaries: [start] }),
    separate: after(commit(closure), commit(correction)),
    together: after(commit(closure, correction)),
    missing: after(gap(closure, correction)),
  };
}

test('forked writers retain permissions and disjoint assertion and retraction state', () => {
  const source = writer('venue');
  const first = source.assert('p', 'Old');
  const left = source.fork(), right = source.fork();
  const original = source.binary();
  assert.deepEqual(left.binary(), original);
  left.retract(first, 'Wrong');
  assert.throws(() => left.retract(first, 'Duplicate'));
  assert.deepEqual(source.binary(), original);
  right.assert('!q', 'New');
  assert.throws(() => left.retract('venue:2', 'Other branch'));
  assert.throws(() => right.assert('r', 'Not declared'));
  assert.notDeepEqual(left.cursor(), right.cursor());
  assert.equal(source.retract(first, 'Still active here'), 'venue:2');
  assert.equal(right.retract(first, 'Still active there'), 'venue:3');
});

test('known Python bytes include the raw opening pin, gap flag and UTF-8 length', () => {
  const source = { name: 'abc', sources: { alice: ['p'] }, rules: [] };
  const opening = new Journal({ policy: source, receiver: 'room' });
  const root = '687a392897456ab5a7e74f59de5ebc79b3acef291f9b9ad005aa93a9696b4302';
  const target = '8937605a4ae61cdfc1e6290417a1f6fcf4f98478aa5b8eab113aee28ceaac101';
  assert.equal(opening.pin, root);
  const bytes = Buffer.from('50574a31' + root + 'c000000004f09f938c', 'hex');
  const checked = opening.apply(new Uint8Array(bytes), { target });
  assert.deepEqual(checked.pins, [root, target]);
  assert.equal(checked.snapshot, '3e4280714f6f43bb6637717971480d69487c26b7c67813240d1b4916766cf24d');
  assert.deepEqual(checked.boundaries, [gap('alice:1')]);
  assert.equal(checked.events[0].evidence, '📌');
  assert.deepEqual(checked.update(), bytes);
  assert.equal(checked.update({ cached: true }).toString('hex'), '50574331' + root + 'c0');
  assert.equal(checked.visibility('p').findings.conflict, 'unknown');
});

test('one event log with three publication histories and two delivery modes', () => {
  const { empty, events, base, separate, together, missing } = meeting();
  const histories = [separate, together, missing];
  assert.equal(new Set(histories.map(j => j.snapshot)).size, 1);
  assert.equal(new Set(histories.map(j => j.pin)).size, 3);
  const since = base.pin;
  for (const [i, journal] of histories.entries()) {
    for (const cached of [false, true]) {
      const bytes = journal.update({ since, cached });
      assert.equal(bytes.includes('Opening evidence'), false);
      assert.equal(bytes.includes('Wrong room'), !cached);
      if (cached) assert.equal(bytes.length, 38);
      const options = { target: journal.pin, cache: cached ? events : null };
      const checked = base.apply(bytes, options);
      assert.deepEqual(checked.events, journal.events);
      assert.deepEqual(checked.pins, journal.pins);
      assert.deepEqual(checked.update(), journal.update());
      assert.equal(checked.visibility('p', { since }).findings.conflict, ['yes', 'no', 'unknown'][i]);
      assert.equal(checked.apply(bytes, options), checked);
      assert.equal(checked.apply(checked.update({ since: checked.pin, cached }), options), checked);
      assert.equal(checked.update({ since: checked.pin }).length, 36);
      assert.throws(() => empty.apply(bytes, options));
      assert.throws(() => base.apply(bytes, { ...options, target: histories[(i + 1) % 3].pin }));
      assert.throws(() => checked.apply(base.update(), { target: since }));
    }
  }
  assert.equal(base.events.length, 1);
  assert.equal(base.visibility('p', { since }).events, 0);
  assert.throws(() => missing.update({ since: separate.pins[2] }));
  assert.throws(() => together.visibility('p', { since: separate.pin }));
  assert.throws(() => separate.update({ since: base.snapshot }));
  assert.throws(() => base.update({ cached: 1 }));
});

test('same opening events cannot substitute a different receiver, policy or prior grouping', () => {
  const { empty, base, separate, together } = meeting();
  const altered = new Journal({ policy, receiver: 'review' });
  const changed = new Journal({ policy: { ...policy, name: 'other' }, receiver });
  const target = separate.pin;
  for (const start of [altered, changed]) {
    assert.notEqual(start.pin, empty.pin);
    assert.throws(() => start.apply(separate.update(), { target }));
  }
  assert.equal(separate.snapshot, together.snapshot);
  assert.throws(() => together.apply(separate.update({ since: target }), { target }));
  assert.throws(() => empty.apply(separate.update(), { target: base.pin }));
  assert.throws(() => empty.apply(separate.update(), { target: separate.snapshot }));
  for (const receiver of ['', 'Desk', 'a'.repeat(49), 'desk.a', null, ['room']]) {
    assert.throws(() => new Journal({ policy, receiver }));
  }
});

test('cache must supply exactly the authenticated events including the saved prefix', () => {
  const { events, base, together } = meeting();
  const target = together.pin;
  const update = together.update({ since: base.pin, cached: true });
  const changed = field => events.map((row, i) => i === 2 ? { ...row, ...field } : row);
  const invalid = [
    undefined, {}, [], Array(3), events.slice(1), events.slice(0, 2), events.toReversed(),
    changed({ evidence: 'Altered' }), changed({ extra: true }), changed({ seq: true }),
    [{ ...events[0], prev: '0'.repeat(64) }, ...events.slice(1)],
    [events[0], { ...events[1], evidence: 'Other' }, events[2]],
    [...events, { ...events[2], seq: 2 }],
  ];
  for (const cache of invalid) {
    assert.throws(() => base.apply(update, { target, cache }));
    assert.throws(() => together.apply(update, { target, cache }));
  }
  assert.throws(() => base.apply(together.update({ since: base.pin }), { target, cache: events }));
  assert.equal(base.apply(update, { target, cache: together.events }).pin, target);
});

test('reject options that could accidentally send old or cached evidence', () => {
  const { base, separate } = meeting();
  for (const input of [base.pin, true, null, undefined, [], { cache: true },
      { cached: undefined }, { since: undefined }, { from: base.pin }]) {
    assert.throws(() => separate.update(input));
  }
  assert.throws(() => separate.update({}, base.pin));
  assert.throws(() => separate.visibility('p', base.pin));
  assert.throws(() => base.apply(separate.update({ since: base.pin }), {
    target: separate.pin, cached: true,
  }));
});

test('reject malformed, incomplete and noncanonical bytes including retries', () => {
  const { empty, events, base, together } = meeting();
  const since = base.pin, target = together.pin;
  for (const cached of [true, false]) {
    const bytes = together.update({ since, cached });
    const options = { target, cache: cached ? events : null };
    for (let i = 0; i < bytes.length; i++) {
      assert.throws(() => base.apply(bytes.subarray(0, i), options));
      const altered = Buffer.from(bytes);
      altered[i] ^= 0x80;
      assert.throws(() => base.apply(altered, options));
      assert.throws(() => together.apply(altered, options));
    }
    for (const control of [0x21, 0x41, 0x02, 0x1f, 0x81]) {
      const mutated = Buffer.from(bytes);
      mutated[36] = control;
      assert.throws(() => base.apply(mutated, options));
    }
    assert.throws(() => base.apply(Buffer.concat([bytes, Buffer.from([1])]), options));
    assert.equal(base.apply(bytes, options).pin, target);
  }
  for (const [offset, value] of [[37, 0x100], [37, 0x8001], [39, 0], [39, 2049], [41, 0xffff]]) {
    const changed = together.update({ since });
    changed.writeUInt16BE(value, offset);
    assert.throws(() => base.apply(changed, { target }));
  }
  for (const data of [null, Buffer.alloc(8 * 1024 * 1024 + 1), together.update().toString('hex')]) {
    assert.throws(() => empty.apply(data, { target }));
  }
});

test('only interleavings within a group can be normalized and all inputs stay pinned', () => {
  const { events } = meeting();
  const data = { receiver, events: structuredClone(events), policy: structuredClone(policy),
    boundaries: [commit('venue:1', 'host:1'), gap('venue:2')] };
  const journal = new Journal(data);
  assert.deepEqual(journal.boundaries[0].events, ['host:1', 'venue:1']);
  assert.equal(journal.update({ cached: true }).subarray(36).toString('hex'), '0081c1');
  const alternative = [
    [commit('venue:2', 'venue:1', 'host:1')], [commit('venue:1', 'host:1', 'venue:1')],
    [commit('venue:1', 'host:1')], [gap()], Array(3), [{ ...data.boundaries[0], extra: 1 }, gap('venue:2')],
  ];
  for (const boundaries of alternative) assert.throws(() => new Journal({ ...data, boundaries }));
  const empty = new Journal({ policy, receiver });
  const unsorted = journal.update({ cached: true });
  unsorted.set([1, 0x80], 36);
  assert.throws(() => empty.apply(unsorted, { target: journal.pin, cache: events }));
  data.policy.sources.venue.splice(0);
  data.events[0].value = 'q';
  data.boundaries[0].kind = 'gap';
  assert.throws(() => { journal.events[0].evidence = 'Other'; });
  assert.throws(() => { journal.boundaries[0].events.pop(); });
  assert.throws(() => { journal.pins.pop(); });
  assert.equal(empty.apply(journal.update(), { target: journal.pin }).pin, journal.pin);
  assert.equal(journal.visibility('p').before, 'unknown');
});

test('all source slots and the 2048-event limit work with repeated writer sequences', () => {
  const names = ['constructor', ...Array.from({ length: 31 }, (_, i) => 'w' + i)].sort();
  const sources = Object.fromEntries(names.map(n => [n, ['p']]));
  const policy = { name: 'limit', sources, rules: [] };
  const empty = new Journal({ policy, receiver });
  const events = [], ids = [];
  for (const name of names) {
    const source = writer(name, policy);
    for (let i = 0; i < 64; i++) ids.push(source.assert('p', i === 0 ? '🚪'.repeat(512) : '\uFEFFx'));
    events.push(...source.packet().events);
  }
  const journal = new Journal({ policy, receiver, events, boundaries: [commit(...ids)] });
  const target = journal.pin;
  const bytes = journal.update({ cached: true });
  assert.equal(bytes.at(-1), 0x9f);
  assert.equal(bytes.length, 36 + 2048);
  assert.equal(empty.apply(bytes, { target, cache: events }).pin, target);
  const full = journal.update();
  assert.equal(empty.apply(full, { target }).pin, target);
  assert.throws(() => empty.apply(Buffer.concat([full, full.subarray(-8)]), { target }));
});
