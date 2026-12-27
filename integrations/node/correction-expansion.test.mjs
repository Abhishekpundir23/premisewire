import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { correctionChoices as offer, answerCorrectionChoices as choose } from './correction-choices.mjs';
import {
  expandCorrectionChoices as expand, answerExpandedChoices as answer, verifyExpandedChoice as verify,
} from './correction-expansion.mjs';
import { Journal } from './journal.mjs';
import { Writer } from './writer.mjs';

const packet = value => Buffer.from(encode(value));
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const policy = { name: 'checks', sources: { qa: ['copper.fast', 'copper.slow', 'slate'], ops: ['print'] },
  rules: [] };
const opening = new Journal({ policy, receiver: 'desk' });
const writer = agent => new Writer({ policy: opening.policyId, sources: policy.sources, agent });
const qa = writer('qa'), ops = writer('ops');
const retired = qa.assert('copper.fast', 'Copper print preview.');
const selection = qa.assert('slate', 'Print run.');
const other = ops.assert('print', 'Copper print run.');
const removal = qa.retract(retired, 'The wrong log.');
const fourth = qa.assert('!copper.fast', 'Print preview.');
const fifth = qa.assert('copper.slow', 'Print run run run.');
const last = qa.assert('slate', 'Run preview.');
const ids = [retired, selection, other, removal, fourth, fifth, last];
const history = { policy, receiver: 'desk', events: [...qa.packet().events, ...ops.packet().events] };
const journal = new Journal({ ...history, boundaries: ids.map(id => ({ kind: 'commit', events: [id] })) });
const request = '  बदलें 📆 Copper print run.  ';
const grant = { pin: journal.pin, writer: 'qa', generation: 2, scope: 'correction-choices' };
const latest = () => ({ ...grant });
const options = ['qa', latest];
const short = ['qa', 'short', latest];
const menu = packet(offer(journal, request, ...short));
const more = packet(choose(menu, journal, request, 'all', ...short));
const inputs = [menu, more, journal, request];
const display = packet(expand(...inputs, ...options));
const reply = packet(answer(display, ...inputs, selection, ...options));

test('Python Unicode vector preserves both short rows, then appends active local IDs in time order', () => {
  const before = journal.update();
  assert.deepEqual(expand(...inputs, ...options), {
    format: 'premisewire/correction-expansion/1',
    parent: 'b53be0e40f33c27612ad440ae5a66bd821582f41ba5f085cbd75e2a1dad78dbd',
    choices: [fifth, fourth, selection, last],
  });
  const copies = [display, menu, more].map(raw => new Uint8Array(raw));
  for (const selected of [fifth, fourth, selection, last, null]) {
    const args = [...copies, journal, request, selected, ...options];
    const result = answer(...args);
    assert.deepEqual(result, {
      format: 'premisewire/expanded-choice/1', selection: selected,
      display: '4d469fed13f519504ac594b7a924a87bcd17af91c1975dcb25739b3e5748e0e1',
    });
    assert.deepEqual(verify(packet(result), ...args), result);
    assert.doesNotMatch(display + packet(result), /preview|copper|slate|print|ops|qa:[13]/i);
  }
  assert.deepEqual(journal.update(), before);
});

const operations = [
  [expand, [menu, more], [journal, request, 'qa']],
  [answer, [display, menu, more], [journal, request, selection, 'qa']],
  [verify, [reply, display, menu, more], [journal, request, selection, 'qa']],
];

test('each operation requires four live reads and rejects even a stable renewal between views', () => {
  for (const [fn, packets, args] of operations) {
    const run = latest => fn(...packets, ...args, latest);
    let reads = 0;
    run(function () { assert.equal(arguments.length, 0); ++reads; return grant; });
    assert.equal(reads, 4);
    for (const when of [1, 2, 3, 4]) {
      for (const change of [null, { pin: opening.pin }, { writer: 'ops' }, { scope: 'other' },
        { generation: 3 }, { extra: true }]) {
        const mutable = latest();
        reads = 0;
        assert.throws(() => run(() => ++reads < when ? mutable : change && Object.assign(mutable, change)));
        if (when === 3 && change?.generation === 3) assert.equal(reads, 4);
      }
    }
    let called = false;
    for (const bad of [null, {}, async () => { called = true; }, function* () {},
      new Proxy(latest, { apply() { called = true; return grant; } })]) {
      assert.throws(() => run(bad));
    }
    assert.equal(called, false);
    assert.throws(() => run(() => { throw new Error(request); }), error =>
      !error.message.includes(request) && error.cause === undefined);
  }
});

test('all caller packets remain bound across all four permission callbacks', () => {
  for (const [fn, packets, args] of operations) {
    for (const i of packets.keys()) {
      for (const when of [1, 2, 3, 4]) {
        let reads = 0;
        const copies = packets.map(raw => new Uint8Array(raw));
        assert.throws(() => fn(...copies, ...args, () => {
          if (++reads === when) copies[i][0] ^= 1;
          return grant;
        }));
        assert.equal(reads, when);
      }
    }
  }
});

test('a different request, grant or journal grouping invalidates each stage', () => {
  const grouped = new Journal({ ...history, boundaries: [{ kind: 'commit', events: ids }] });
  assert.equal(grouped.snapshot, journal.snapshot);
  assert.notEqual(grouped.pin, journal.pin);
  for (const [fn, packets, args] of operations) {
    for (const [log, text, read] of [[grouped, request, () => ({ ...grant, pin: grouped.pin })],
      [journal, request.trim(), latest], [journal, request, () => ({ ...grant, generation: 3 })]]) {
      assert.throws(() => fn(...packets, log, text, ...args.slice(2), read));
    }
  }
});

test('reject malformed bytes and swapped stages before permission lookup', () => {
  let reads = 0;
  const read = () => { ++reads; return grant; };
  for (const [fn, packets, args] of operations) {
    assert.throws(() => fn(...packets, ...args));
    assert.throws(() => fn(...packets, ...args, read, undefined));
    for (const [i, raw] of packets.entries()) {
      for (const bad of [null, undefined, raw.toString(), new Proxy(raw, {}), new Uint16Array(1),
        Buffer.alloc(0), Buffer.alloc(raw === display ? 131073 : 513), Buffer.from('private invalid JSON'),
        Buffer.from([0xff]), Buffer.from('null'), Buffer.from(raw + '\n'),
        Buffer.from('{"format":"private",' + raw.toString().slice(1)),
        packet({ ...JSON.parse(raw), extra: true }),
        ...[menu, more, display, reply].filter(other => other !== raw)]) {
        assert.throws(() => fn(...packets.with(i, bad), ...args, read),
          error => !/private/.test(error.message));
      }
    }
  }
  assert.equal(reads, 0);
});

test('only an exact Show all reply to an expandable short menu can open this stage', () => {
  let reads = 0;
  const read = () => { ++reads; return grant; };
  for (const change of [{ more: false }, { view: 'all' }, { choices: [fifth, fifth] },
    { choices: [fifth, other] }, { context: 'A'.repeat(64) }]) {
    const altered = packet({ ...JSON.parse(menu), ...change });
    const bound = packet({ ...JSON.parse(more), menu: hash(altered) });
    assert.throws(() => expand(altered, bound, journal, request, 'qa', read));
  }
  for (const change of [{ selection: null }, { selection: fifth }, { menu: '0'.repeat(64) }]) {
    const altered = packet({ ...JSON.parse(more), ...change });
    assert.throws(() => expand(menu, altered, journal, request, 'qa', read));
  }
  assert.equal(reads, 0);
});

test('reject malformed displays, hidden selections and substituted replies before lookup', () => {
  let reads = 0;
  const read = () => { ++reads; return grant; };
  const args = [...inputs, selection, 'qa', read];
  for (const selected of [undefined, '', 'all', false, 0, [selection], new String(selection),
    'qa:02', 'qa:2049', 'qa:7', retired, removal, other]) {
    assert.throws(() => answer(display, ...inputs, selected, 'qa', read));
    assert.throws(() => verify(reply, display, ...inputs, selected, 'qa', read));
  }
  const lists = [null, [fifth, fourth], [fourth, fifth, selection], [fifth, fourth, last, selection],
    ...[other, fifth, 'qa:0', 'qa:01', 'qa:2049', null].map(id => [fifth, fourth, selection, id])];
  for (const change of [{ parent: '0'.repeat(64) }, { format: 'wrong' },
    ...lists.map(choices => ({ choices }))]) {
    const altered = packet({ ...JSON.parse(display), ...change });
    const bound = packet({ ...JSON.parse(reply), display: hash(altered) });
    assert.throws(() => answer(altered, ...args));
    assert.throws(() => verify(bound, altered, ...args));
  }
  for (const change of [{ display: hash(menu) }, { selection: null }, { selection: last }]) {
    assert.throws(() => verify(packet({ ...JSON.parse(reply), ...change }), display, ...args));
  }
  assert.equal(reads, 0);
});

test('even a matching display digest cannot authorize omitted or ineligible rows', () => {
  for (const rest of [[selection], [retired, selection], [selection, removal], [selection, 'qa:7']]) {
    const altered = packet({ ...JSON.parse(display), choices: [fifth, fourth, ...rest] });
    const bound = packet({ ...JSON.parse(reply), display: hash(altered) });
    const args = [altered, ...inputs, selection, ...options];
    assert.throws(() => answer(...args));
    assert.throws(() => verify(bound, ...args));
  }
});

test('a maximum journal still uses only small packets and numeric sequence order', () => {
  const name = 'w'.repeat(48);
  const policy = { name: 'large', sources: { [name]: ['p'] }, rules: [] };
  const opening = new Journal({ policy, receiver: 'room' });
  const source = new Writer({ policy: opening.policyId, sources: policy.sources, agent: name });
  const ids = Array.from({ length: 2048 }, () => source.assert('p', 'same'));
  const log = new Journal({ policy, receiver: 'room', events: source.packet().events,
    boundaries: [{ kind: 'commit', events: ids }] });
  const current = () => ({ ...grant, pin: log.pin, writer: name, generation: 2147483647 });
  const short = [name, 'short', current];
  const menu = packet(offer(log, request, ...short));
  const more = packet(choose(menu, log, request, 'all', ...short));
  const display = packet(expand(menu, more, log, request, name, current));
  assert.deepEqual(JSON.parse(display).choices, [...ids.slice(-2).reverse(), ...ids.slice(0, -2)]);
  const args = [display, menu, more, log, request, ids.at(-1), name, current];
  const reply = packet(answer(...args));
  assert.equal(verify(reply, ...args).selection, ids.at(-1));
  assert.ok(display.length > 65536 && display.length <= 131072);
  for (const raw of [menu, more, reply]) assert.ok(raw.length <= 512);
});
