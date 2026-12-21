import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { choose } from '../../experiments/journal_route/peer.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const policy = {
  name: 'dispatch', sources: { constructor: ['paid'], desk: ['held'], gate: ['open'], audit: ['seen'] },
  rules: [],
};
const receiver = 'depot';
const root = new Journal({ policy, receiver });
const profile = { mbps: 1, delay_us: 0 };
const writer = agent => new Writer({ policy: root.policyId, agent, sources: policy.sources });
const blocks = letters => [...letters].map(letter => letter.repeat(64)).join('');

function journal(at, ...writers) {
  const events = writers.flatMap(w => w.packet().events);
  const boundaries = events.map(row => ({ kind: 'commit', events: [row.agent + ':' + row.seq] }));
  return new Journal({ policy, receiver: at, events, boundaries });
}

function fixture() {
  const bill = writer('constructor'), desk = writer('desk');
  bill.assert('paid', blocks('abcdefgh'));
  const paid = journal('accounts', bill);
  bill.assert('paid', blocks('ijklmnop'));
  const local = journal('accounts', bill);
  const hold = desk.assert('held', 'Inspect parcel');
  const release = desk.assert('!held', 'Inspection complete');
  const other = desk.fork();
  desk.retract(hold, 'Cleared');
  other.retract(release, 'Hold remains');
  return { paid, local, end: journal(receiver, bill, desk), alternate: journal(receiver, bill, other) };
}

test('no request for unavailable, identical or older local history', () => {
  const { paid, local } = fixture();
  for (const other of [null, root, paid, local]) {
    assert.deepEqual(choose(local, other, profile), {
      route: 'inline', request: Buffer.alloc(0), credit: 0, overhead: 0, delay: 19,
    });
  }
  assert.equal(choose(root, null, { mbps: 10000, delay_us: 10000000 }).delay, 12500187500);
});

test('one byte of credit over the combined costs is required to send an inventory', () => {
  const { local } = fixture();
  const request = root.inventory(local);
  const overhead = request.length + 69 + 4 * 5 + 32;
  const credit = 16 * 32;
  const delay = credit - overhead;
  const at = bytes => choose(root, local, { mbps: 8, delay_us: bytes - 150 });
  assert.deepEqual(at(delay - 1), { route: 'partial', request, credit, overhead, delay: delay - 1 });
  assert.deepEqual(at(delay), { route: 'inline', request: Buffer.alloc(0), credit, overhead, delay });
  assert.equal(at(delay + 1).route, 'inline');
});

test('sample UTF-8 bytes per new row and count repeated middle bytes once across writers', () => {
  const bill = writer('constructor'), gate = writer('gate'), desk = writer('desk');
  bill.assert('paid', blocks('ABCDEFGH'));
  desk.assert('held', 'Manual hold');
  const opening = journal(receiver, bill, desk);
  const center = '🚚'.repeat(4);
  bill.assert('paid', 'a'.repeat(24) + center + 'a'.repeat(24) + 't'.repeat(63));
  bill.assert('paid', 'k'.repeat(63));
  gate.assert('open', '🚚'.repeat(16) + 'm'.repeat(64));
  gate.assert('open', 'a'.repeat(23) + '🛑'.repeat(10) + 'z');
  const local = journal('warehouse', bill, gate);
  const choice = choose(opening, local, profile);
  assert.equal(choice.credit, 3 * 32);
  // The desk has no local rows, the gate has no opening rows and audit has neither.
  assert.equal(choice.overhead, opening.inventory(local).length + 69 + 4 * 5 + 3 * 32);
  assert.equal(choice.route, 'inline');
  assert.equal(choice.request.length, 0);
});

test('reject forks, foreign histories and invalid profiles before selecting either route', () => {
  const { local } = fixture();
  const fork = writer('constructor');
  fork.assert('paid', 'Changed bill');
  const wrong = new Journal({ policy: { ...policy, name: 'other' }, receiver });
  for (const cache of [undefined, {}, wrong, journal(receiver, fork), new Proxy(local, {})]) {
    assert.throws(() => choose(local, cache, profile));
  }
  assert.throws(() => choose(Object.create(Journal.prototype), null, profile));
  assert.throws(() => choose(root, local, profile, 'extra'));
  for (const bad of [null, [], {}, { ...profile, other: 1 }, { ...profile, [Symbol()]: 1 },
    Object.create(profile), { mbps: 10 }, { delay_us: 1 }]) {
    assert.throws(() => choose(root, null, bad));
  }
  for (const [key, values] of [['mbps', [0, 10001]], ['delay_us', [-1, 10000001]]]) {
    for (const value of [...values, null, '1', true, NaN, Infinity, 1.5, 1n]) {
      assert.throws(() => choose(root, local, { ...profile, [key]: value }));
    }
  }
  let reads = 0;
  assert.throws(() => choose(root, local, { ...profile, get mbps() { reads++; return 1; } }));
  assert.equal(reads, 0);
});

test('fixture runner checks both routes against the same approval and competing correction', () => {
  const { local, end, alternate } = fixture();
  const profiles = [profile, { mbps: 1000, delay_us: 10000 }];
  const hex = value => value.toString('hex');
  const row = {
    policy, receiver, profiles, opening: hex(root.update()), since: root.pin,
    local_receiver: local.receiver, local: hex(local.update()), local_pin: local.pin,
    end: hex(end.update()), target: end.pin, alternate: hex(alternate.update()), other_target: alternate.pin,
  };
  const missing = { ...row, local_receiver: null, local: null, local_pin: null, alternate: null, other_target: null };
  const script = fileURLToPath(new URL('../../experiments/journal_route/peer.mjs', import.meta.url));
  const [both, direct] = JSON.parse(execFileSync(process.execPath, [script], { input: JSON.stringify([row, missing]) }));
  const request = root.inventory(local);
  const { frame, suffix } = end.supply(root, request);
  assert.deepEqual(both[0], { ...choose(root, local, profile),
    request: hex(request), frame: hex(frame), suffix: hex(suffix) });
  assert.deepEqual(both[1], { ...choose(root, local, profiles[1]), request: '', frame: row.end, suffix: '' });
  for (const result of direct) {
    assert.equal(result.route, 'inline');
    assert.equal(result.frame, row.end);
    assert.equal(result.request, '');
  }
});
