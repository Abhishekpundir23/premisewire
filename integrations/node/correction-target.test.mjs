import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { checkCorrectionTarget as check, verifyCorrectionTarget as verify } from './correction-target.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const format = 'premisewire/correction-target/1';
const packet = report => Buffer.from(encodeChallenge(report));
const request = 'Move the private booking one day later.';
const policy = { name: 'booking', sources: { host: ['p'], guest: ['p'] }, rules: [] };
const empty = new Journal({ policy, receiver: 'desk' });
const writer = agent => new Writer({ policy: empty.policyId, sources: policy.sources, agent });
const host = writer('host'), guest = writer('guest');
const retired = host.assert('p', 'Private old evidence');
const foreign = guest.assert('!p', 'Private guest evidence');
const active = host.assert('p', 'Private second evidence');
const removal = host.retract(retired, 'Private change');
const other = host.assert('!p', 'Private latest evidence');
const events = [...host.packet().events, ...guest.packet().events];
const history = { policy, receiver: 'desk', events };
const ids = [retired, foreign, active, removal, other];
const journal = new Journal({ ...history, boundaries: ids.map(id => ({ kind: 'commit', events: [id] })) });
const grant = { pin: journal.pin, writer: 'host', generation: 7 };
const latest = () => ({ ...grant });
const inputs = [journal, request, active, 'host'];
const accepted = check(...inputs, latest);

test('known Python journal pin and Unicode context preserve quotes and surrounding spaces', () => {
  const policy = { name: 'abc', sources: { alice: ['p'] }, rules: [] };
  const opening = new Journal({ policy, receiver: 'room' });
  const pin = '8937605a4ae61cdfc1e6290417a1f6fcf4f98478aa5b8eab113aee28ceaac101';
  const frame = Buffer.from('50574a31' + opening.pin + 'c000000004f09f938c', 'hex');
  const saved = opening.apply(frame, { target: pin });
  const expected = {
    format, context: 'ec5be2c9da4f3db13008a55931b1da25e8ed280443407361e2cdb7a99c6921fb', target: 'alice:1',
  };
  const args = [saved, '  बदलें "📆" — Café?  ', 'alice:1', 'alice',
    () => ({ pin, writer: 'alice', generation: 2147483647 })];
  assert.deepEqual(check(...args), expected);
  assert.deepEqual(verify(new Uint8Array(packet(expected)), ...args), expected);
});

test('two independent permission reads per call, no text disclosure and no journal writes', () => {
  const before = journal.update();
  let reads = 0;
  function current() {
    assert.equal(arguments.length, 0);
    ++reads;
    return grant;
  }
  const result = check(...inputs, current);
  assert.equal(reads, 2);
  assert.deepEqual(Object.keys(result).sort(), ['context', 'format', 'target']);
  assert.equal(result.target, active);
  assert.doesNotMatch(packet(result).toString(), /private/i);
  assert.deepEqual(verify(packet(result), ...inputs, current), result);
  assert.equal(reads, 4);
  // The host must decide which active assertion, if any, the user meant.
  assert.equal(check(journal, request, other, 'host', latest).target, other);
  assert.deepEqual(journal.update(), before);
});

test('explicit null requests clarification even without assertions and still needs permission', () => {
  const args = [empty, request, null, 'host'];
  const current = () => ({ pin: empty.pin, writer: 'host', generation: 1 });
  const result = check(...args, current);
  assert.equal(result.target, null);
  assert.deepEqual(verify(packet(result), ...args, current), result);
  assert.throws(() => verify(packet(result), ...args, () => null));
  assert.throws(() => check(...args, () => null));
  assert.throws(() => check(empty, request, 'host:1', 'host', current));
});

test('a retracted assertion, retraction event and absent ID cannot become correction targets', () => {
  for (const target of [retired, removal, 'host:5', 'host:2048']) {
    const args = [journal, request, target, 'host', latest];
    assert.throws(() => check(...args), /active/);
    assert.throws(() => verify(packet({ ...accepted, target }), ...args), /active/);
  }
});

test('reject foreign, malformed and implicit proposals before permission lookup', () => {
  let reads = 0;
  const current = () => { ++reads; return grant; };
  for (const proposal of [undefined, false, 2, {}, [active], new String(active), foreign, 'null', '',
    'host', 'Host:2', 'host:0', 'host:02', 'host:٢', 'host:-2', 'host:2.0', 'host:2049',
    'host:2\n', 'host:2 ', ' host:2', 'host:2:2']) {
    assert.throws(() => check(journal, request, proposal, 'host', current));
    assert.throws(() => verify(packet(accepted), journal, request, proposal, 'host', current));
  }
  for (const name of ['unknown', 'constructor', 'Host', null, ['host']]) {
    assert.throws(() => check(journal, request, null, name, current));
  }
  for (const fake of [{ ...journal }, Object.create(Journal.prototype), new Proxy(journal, {})]) {
    assert.throws(() => check(fake, request, active, 'host', current));
  }
  assert.throws(() => check(...inputs, current, 'extra'));
  assert.throws(() => verify(packet(accepted), ...inputs, current, 'extra'));
  assert.equal(reads, 0);
});

test('request limits count Unicode scalars and reject blank, malformed and control text', () => {
  const limit = '📆'.repeat(512);
  assert.equal(check(journal, limit, active, 'host', latest).target, active);
  for (const value of [null, undefined, 3, [request], '', '  \u3000', limit + 'a', '\ud800',
    'a\u0000', 'a\n', 'a\u007f', 'a\u009f', 'a\u2028', 'a\u202e', 'a\u2066', 'a\u2069']) {
    assert.throws(() => check(journal, value, active, 'host', latest));
  }
});

test('a fresh generation, different request, writer or publication history invalidates old bytes', () => {
  const raw = packet(accepted);
  assert.throws(() => verify(raw, ...inputs, () => ({ ...grant, generation: 8 })), /context/);
  assert.throws(() => verify(raw, journal, request + ' ', active, 'host', latest), /context/);
  const clarify = check(journal, request, null, 'host', latest);
  assert.throws(() => verify(packet(clarify), journal, request, null, 'guest',
    () => ({ ...grant, writer: 'guest' })), /context/);
  const grouped = new Journal({ ...history, boundaries: [{ kind: 'commit', events: ids }] });
  assert.equal(grouped.snapshot, journal.snapshot);
  assert.notEqual(grouped.pin, journal.pin);
  assert.throws(() => verify(raw, grouped, request, active, 'host',
    () => ({ ...grant, pin: grouped.pin })), /context/);
});

test('both calls refuse stale or denied samples, even when the same object changes in place', () => {
  for (const run of [read => check(...inputs, read), read => verify(packet(accepted), ...inputs, read)]) {
    for (const change of [{ pin: empty.pin }, { writer: 'guest' }, { generation: 8 }, null]) {
      const reused = latest();
      let count = 0;
      assert.throws(() => run(() => {
        if (++count === 1) return reused;
        return change && Object.assign(reused, change);
      }));
      assert.equal(count, 2);
    }
    for (const denied of [null, undefined, false, {}, { ...grant, pin: empty.pin },
      { ...grant, writer: 'guest' }, { ...grant, extra: false }, { ...grant, [Symbol()]: true },
      Object.create(grant), new Proxy(grant, {}), Promise.resolve(grant),
      Object.defineProperty(latest(), 'writer', { enumerable: false }),
      ...[0, -1, 1.5, 2147483648, '7', true, NaN].map(generation => ({ ...grant, generation }))]) {
      assert.throws(() => run(() => denied));
    }
    let accessed = false;
    assert.throws(() => run(() => ({ ...grant, get pin() { accessed = true; return grant.pin; } })));
    for (const invalid of [null, {}, new Proxy(latest, {}), async () => { accessed = true; }, function* () {}]) {
      assert.throws(() => run(invalid));
    }
    assert.equal(accessed, false);
    assert.throws(() => run(() => { throw new Error(request); }), error =>
      !error.message.includes(request) && error.cause === undefined);
  }
});

test('verify rejects invalid bytes, structure and substituted targets before permission lookup', () => {
  const raw = packet(accepted);
  const { context, target } = accepted;
  let reads = 0;
  const current = () => { ++reads; return grant; };
  for (const data of [raw.toString(), null, new Uint16Array(1), Buffer.alloc(0), Buffer.alloc(513),
    Buffer.from('private malformed packet'), Buffer.from([0xff]), Buffer.from('null'),
    Buffer.from(JSON.stringify({ format, context, target })), Buffer.from(raw + '\n'),
    Buffer.from('{"format":"' + format + '",' + raw.toString().slice(1)),
    Buffer.from(raw.toString().replace('host', '\\u0068ost')),
    packet({ format, context }), packet({ context, target }), packet({ format, target }),
    ...[{ format: format + '0' }, { extra: true }, { context: 'A'.repeat(64) }, { context: 'a'.repeat(63) },
      { context: 1 }, { target: foreign }, { target: null }, { target: other }, { target: [target] }]
      .map(change => packet({ ...accepted, ...change }))]) {
    assert.throws(() => verify(data, ...inputs, current), error => !/private/i.test(error.message));
  }
  assert.throws(() => verify(raw, journal, request, other, 'host', current));
  assert.throws(() => verify(raw, journal, request, null, 'host', current));
  assert.equal(reads, 0);
});

test('mutation of received bytes at either permission read invalidates verification', () => {
  for (const when of [1, 2]) {
    const raw = packet(accepted);
    let reads = 0;
    assert.throws(() => verify(raw, ...inputs, () => {
      if (++reads === when) raw[0] ^= 1;
      return grant;
    }), /changed/);
    assert.equal(reads, when);
  }
});
