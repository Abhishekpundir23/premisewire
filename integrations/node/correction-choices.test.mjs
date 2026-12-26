import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import {
  correctionChoices as offer, verifyCorrectionChoices as verifyMenu,
  answerCorrectionChoices as answer, verifyCorrectionChoice as verifyReply,
} from './correction-choices.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const packet = value => Buffer.from(encode(value));
const scope = 'correction-choices';
const policy = { name: 'desk', sources: { host: ['p', 'common.run'], guest: ['p'] }, rules: [] };
const empty = new Journal({ policy, receiver: 'room' });
const writer = agent => new Writer({ policy: empty.policyId, sources: policy.sources, agent });
const host = writer('host'), guest = writer('guest');
const rare = host.assert('p', 'Private Rare k');
const old = host.assert('p', 'Private rare');
const foreign = guest.assert('p', 'Private rare');
const third = host.assert('!common.run', 'Private please UPDATE job K 7');
const fourth = host.assert('common.run', 'Private Common common Run');
const fifth = host.assert('!common.run', 'Private');
const last = host.assert('common.run', 'Private');
const removal = host.retract(old, 'Private rare');
const events = [...host.packet().events, ...guest.packet().events];
const ids = [rare, old, foreign, third, fourth, fifth, last, removal];
const history = { policy, receiver: 'room', events };
const journal = new Journal({ ...history, boundaries: ids.map(id => ({ kind: 'commit', events: [id] })) });
const request = 'Private RARE-common_run common run';
const grant = { pin: journal.pin, writer: 'host', generation: 7, scope };
const latest = () => ({ ...grant });
const short = ['host', 'short', latest], all = ['host', 'all', latest];
const menu = offer(journal, request, ...short);
const expanded = offer(journal, request, ...all);
const data = packet(menu), full = packet(expanded);
const reply = answer(data, journal, request, rare, ...short);
const received = packet(reply);

test('Python Unicode vector preserves exact request, context and canonical menu digest', () => {
  const policy = { name: 'abc', sources: { alice: ['p'] }, rules: [] };
  const opening = new Journal({ policy, receiver: 'room' });
  const pin = '8937605a4ae61cdfc1e6290417a1f6fcf4f98478aa5b8eab113aee28ceaac101';
  const frame = Buffer.from('50574a31' + opening.pin + 'c000000004f09f938c', 'hex');
  const saved = opening.apply(frame, { target: pin });
  const args = [saved, '  बदलें "📆" — Café?  '];
  const options = ['alice', 'short', () => ({ pin, writer: 'alice', generation: 2147483647, scope })];
  const expected = {
    format: 'premisewire/correction-choices/1', view: 'short', choices: ['alice:1'], more: false,
    context: 'ec5be2c9da4f3db13008a55931b1da25e8ed280443407361e2cdb7a99c6921fb',
  };
  assert.deepEqual(offer(...args, ...options), expected);
  const raw = new Uint8Array(packet(expected));
  assert.deepEqual(verifyMenu(raw, ...args, ...options), expected);
  assert.deepEqual(answer(raw, ...args, 'alice:1', ...options), {
    format: 'premisewire/correction-choice/1', selection: 'alice:1',
    menu: '4f1baf1326ce7d1512fcd7324246b60eb80ba321112e9a63528a6f2f4886bccc',
  });
  assert.throws(() => answer(raw, ...args, 'all', ...options));
});

test('rank distinct matches across active own assertions only, breaking ties by newest sequence', () => {
  // Rare scores five, common + run score four, and private adds one everywhere.
  assert.deepEqual(menu.choices, [rare, last]);
  assert.equal(menu.more, true);
  assert.deepEqual(expanded.choices, [rare, third, fourth, fifth, last]);
  assert.equal(expanded.more, false);
  assert.equal(menu.context, expanded.context);
  const rank = text => offer(journal, text, ...short).choices;
  assert.deepEqual(rank('PLEASE update Job K'), [last, fifth]);
  assert.deepEqual(rank('K'), [rare, last]);
  assert.deepEqual(rank('7'), [third, last]);
  assert.deepEqual(rank('📆'.repeat(512)), [last, fifth]);
  for (const raw of [data, full, received]) {
    assert.doesNotMatch(raw.toString(), /private|guest|common|rare|host:2|host:7/i);
  }
  const two = new Journal({ ...history, events: events.slice(0, 2),
    boundaries: [{ kind: 'commit', events: [rare, old] }] });
  const pair = offer(two, request, 'host', 'short', () => ({ ...grant, pin: two.pin }));
  assert.deepEqual(pair.choices, [old, rare]);
  assert.equal(pair.more, false);
});

test('the user can choose either displayed ID, expand under a new menu, or decline', () => {
  const before = journal.update();
  for (const [raw, args, shown] of [[data, short, menu], [full, all, expanded]]) {
    assert.deepEqual(verifyMenu(raw, journal, request, ...args), shown);
    for (const selection of [...shown.choices, null, ...(shown.more ? ['all'] : [])]) {
      const result = answer(raw, journal, request, selection, ...args);
      assert.equal(result.selection, selection);
      assert.deepEqual(verifyReply(packet(result), raw, journal, request, selection, ...args), result);
    }
  }
  assert.throws(() => verifyReply(received, full, journal, request, rare, ...all));
  assert.deepEqual(journal.update(), before);
});

test('empty views accept only an explicit null and require display permission', () => {
  for (const view of ['short', 'all']) {
    const args = ['host', view, () => ({ ...grant, pin: empty.pin, generation: 1 })];
    const shown = offer(empty, request, ...args);
    assert.deepEqual(shown.choices, []);
    assert.equal(shown.more, false);
    const raw = packet(shown);
    assert.equal(answer(raw, empty, request, null, ...args).selection, null);
    assert.throws(() => answer(raw, empty, request, 'all', ...args));
    assert.throws(() => answer(raw, empty, request, null, 'host', view, () => null));
  }
});

test('maximum writer and sequence fit in the all view and sort numerically in short', () => {
  const name = 'w'.repeat(48);
  const policy = { name: 'large', sources: { [name]: ['p'] }, rules: [] };
  const opening = new Journal({ policy, receiver: 'room' });
  const source = new Writer({ policy: opening.policyId, sources: policy.sources, agent: name });
  const ids = Array.from({ length: 2048 }, () => source.assert('p', 'same'));
  const log = new Journal({ policy, receiver: 'room', events: source.packet().events,
    boundaries: [{ kind: 'commit', events: ids }] });
  const current = () => ({ pin: log.pin, writer: name, generation: 2147483647, scope });
  const args = [log, request, name, 'all', current];
  const raw = packet(offer(...args));
  assert.ok(raw.length > 65536 && raw.length <= 131072);
  assert.deepEqual(verifyMenu(raw, ...args).choices, ids);
  assert.deepEqual(offer(log, request, name, 'short', current).choices, ids.slice(-2).reverse());
  assert.equal(answer(raw, log, request, ids.at(-1), name, 'all', current).selection, ids.at(-1));
});

const operations = [
  read => offer(journal, request, 'host', 'short', read),
  read => verifyMenu(data, journal, request, 'host', 'short', read),
  read => answer(data, journal, request, rare, 'host', 'short', read),
  read => verifyReply(received, data, journal, request, rare, 'host', 'short', read),
];

test('every operation samples a synchronous, separate display grant twice and catches reuse', () => {
  for (const run of operations) {
    let reads = 0;
    run(function () { assert.equal(arguments.length, 0); ++reads; return grant; });
    assert.equal(reads, 2);
    for (const change of [null, { pin: empty.pin }, { writer: 'guest' }, { scope: 'other' }, { generation: 8 }]) {
      const reused = latest();
      let count = 0;
      assert.throws(() => run(() => ++count === 1 ? reused : change && Object.assign(reused, change)));
      assert.equal(count, 2);
    }
    let accessed = false;
    for (const invalid of [null, {}, new Proxy(latest, {}), async () => { accessed = true; }, function* () {}]) {
      assert.throws(() => run(invalid));
    }
    const { pin, writer, generation } = grant;
    for (const state of [null, { pin, writer, generation }, { ...grant, extra: true }, Promise.resolve(grant),
      new Proxy(grant, {}), Object.create(grant), { ...grant, [Symbol()]: 'other' },
      { ...grant, get scope() { accessed = true; return scope; } },
      Object.defineProperty(latest(), 'writer', { enumerable: false }),
      ...[0, -1, 1.5, 2147483648, '7', true, NaN].map(generation => ({ ...grant, generation }))]) {
      assert.throws(() => run(() => state));
    }
    assert.equal(accessed, false);
    assert.throws(() => run(() => { throw new Error(request); }), error =>
      !error.message.includes(request) && error.cause === undefined);
  }
});

test('forged menus and changed histories, generations or request text fail replay', () => {
  const grouped = new Journal({ ...history, boundaries: [{ kind: 'commit', events: ids }] });
  assert.equal(grouped.snapshot, journal.snapshot);
  assert.notEqual(grouped.pin, journal.pin);
  for (const [log, text, read] of [[grouped, request, () => ({ ...grant, pin: grouped.pin })],
    [journal, request + ' ', latest], [journal, request, () => ({ ...grant, generation: 8 })]]) {
    const args = ['host', 'short', read];
    assert.throws(() => verifyMenu(data, log, text, ...args));
    assert.throws(() => answer(data, log, text, rare, ...args));
    assert.throws(() => verifyReply(received, data, log, text, rare, ...args));
  }
  for (const change of [{ more: false }, { context: '0'.repeat(64) },
    ...[old, removal, 'host:2048', third].map(id => ({ choices: [rare, id] })),
    { choices: [last, rare] }]) {
    const forged = packet({ ...menu, ...change });
    assert.throws(() => verifyMenu(forged, journal, request, ...short));
    assert.throws(() => answer(forged, journal, request, rare, ...short));
  }
  assert.throws(() => verifyMenu(packet({ ...expanded, choices: expanded.choices.toReversed() }),
    journal, request, ...all));
});

test('invalid inputs and implicit or undisplayed selections fail before any permission read', () => {
  let reads = 0;
  const read = () => { ++reads; return grant; };
  const args = ['host', 'short', read];
  for (const fake of [new Proxy(journal, {}), Object.create(Journal.prototype), { ...journal }]) {
    assert.throws(() => offer(fake, request, ...args));
  }
  for (const text of [null, '', '  ', 'x\n', 'x\u2069', '\ud800', '📆'.repeat(513), [request]]) {
    assert.throws(() => offer(journal, text, ...args));
  }
  for (const view of [false, 'full', undefined, ['short'], new String('all')]) {
    assert.throws(() => offer(journal, request, 'host', view, read));
  }
  for (const name of [null, 'constructor', 'other', ['host']]) {
    assert.throws(() => offer(journal, request, name, 'short', read));
  }
  for (const selection of [undefined, false, 1, '', 'null', [rare], new String(rare), new Proxy({}, {}),
    'ALL', 'host:01', 'host:1 ', 'host:2049', foreign, old, removal, third]) {
    assert.throws(() => answer(data, journal, request, selection, ...args));
    assert.throws(() => verifyReply(received, data, journal, request, selection, ...args));
  }
  assert.throws(() => answer(full, journal, request, 'all', 'host', 'all', read));
  assert.throws(() => verifyMenu(data, journal, request, 'guest', 'short', read));
  assert.throws(() => verifyMenu(data, journal, request, 'host', 'all', read));
  assert.throws(() => offer(journal, request, ...args, true));
  assert.throws(() => verifyMenu(data, journal, request, ...args, true));
  assert.throws(() => answer(data, journal, request, rare, ...args, true));
  assert.throws(() => verifyReply(received, data, journal, request, rare, ...args, true));
  assert.equal(reads, 0);
});

test('reject malformed, noncanonical and substituted packets before lookup without echoing text', () => {
  let reads = 0;
  const args = ['host', 'short', () => { ++reads; return grant; }];
  function bad(raw) {
    return [undefined, null, raw.toString(), new Proxy(raw, {}), new Uint16Array(1), Buffer.alloc(0),
      Buffer.from('private invalid JSON'), Buffer.from([0xff]), Buffer.from('null'), Buffer.from(raw + '\n'),
      Buffer.from('{"format":"private",' + raw.toString().slice(1)),
      Buffer.from(raw.toString().replace('host', '\\u0068ost'))];
  }
  const safe = error => !/private/i.test(error.message);
  const wrongLists = [null, [rare], [rare, rare], [rare, last, fifth], [rare, foreign],
    [rare, null], [rare, 'host:0'], [rare, 'host:01'], [rare, 'host:2049']];
  const edits = [{ format: reply.format }, { context: 'A'.repeat(64) }, { extra: true }, { more: 1 },
    { view: 'all' }, ...wrongLists.map(choices => ({ choices }))];
  for (const raw of [...bad(data), Buffer.alloc(131073), Buffer.from(JSON.stringify(menu)),
    ...edits.map(edit => packet({ ...menu, ...edit }))]) {
    assert.throws(() => verifyMenu(raw, journal, request, ...args), safe);
    assert.throws(() => answer(raw, journal, request, rare, ...args), safe);
  }
  for (const raw of [...bad(received), Buffer.alloc(513),
    ...[{ format: menu.format }, { menu: '0'.repeat(64) }, { extra: true }, { selection: last },
      { selection: null }].map(edit => packet({ ...reply, ...edit }))]) {
    assert.throws(() => verifyReply(raw, data, journal, request, rare, ...args), safe);
  }
  for (const selected of [null, 'all', last]) {
    assert.throws(() => verifyReply(received, data, journal, request, selected, ...args), safe);
  }
  assert.equal(reads, 0);
});

test('the original menu and reply bytes must survive both callbacks unchanged', () => {
  for (const when of [1, 2]) {
    for (const run of [
      (m, r, read) => verifyMenu(m, journal, request, 'host', 'short', () => read(m)),
      (m, r, read) => answer(m, journal, request, rare, 'host', 'short', () => read(m)),
      (m, r, read) => verifyReply(r, m, journal, request, rare, 'host', 'short', () => read(m)),
      (m, r, read) => verifyReply(r, m, journal, request, rare, 'host', 'short', () => read(r)),
    ]) {
      let count = 0;
      assert.throws(() => run(Buffer.from(data), Buffer.from(received), bytes => {
        if (++count === when) bytes[0] ^= 1;
        return grant;
      }), /changed/);
      assert.equal(count, when);
    }
  }
});
