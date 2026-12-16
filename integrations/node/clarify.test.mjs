import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { clarificationReply, openClarification } from './clarify.mjs';

const capture = name => JSON.parse(readFileSync(
  new URL(`../../examples/rerun/${name}.json`, import.meta.url), 'utf8'));
const before = capture('before');
const after = capture('after');
const config = {
  caseId: 'parcel', baseline: before.fingerprint, observed: after.fingerprint,
  turn: 'round-2', anchor: 'status', mode: 'focused',
};
const open = delta => openClarification({ ...config, ...delta });
const send = (handle, choice) => encodeChallenge(clarificationReply(handle.question, choice));
const status = { status: 'unknown' };
const receipt = { receipt_current: false };
const values = { status, receipt, both: { ...status, ...receipt } };
const host = {
  state: 'active', confirmed: 'status', grant: 'both',
  load: () => [before, after], latest: () => after.fingerprint,
};

test('the frozen question and canonical reply bind the exact turn and requested operation', () => {
  const handle = open();
  const { question } = handle;
  assert.ok(Object.isFrozen(handle) && Object.isFrozen(question));
  assert.deepEqual(question, {
    format: 'premisewire/clarify/1', case: config.caseId, baseline: config.baseline,
    observed: config.observed, turn: config.turn, anchor: config.anchor, mode: config.mode,
  });
  const expected = {
    format: 'premisewire/clarify-reply/1',
    question: '72d1a3db64fa5e7d2b054439255aa4a631a7b68984cf87b9424d1e6815cad9cb',
    choice: 'keep',
  };
  const text = encodeChallenge(question);
  for (const data of [JSON.parse(text), text, Buffer.from(text + '\n')]) {
    assert.deepEqual(clarificationReply(data, 'keep'), expected);
  }
  for (const bad of [text + '\r\n', text + '\n\n', Buffer.from([255]), ' '.repeat(513),
    text.replace('"status"', '"status","anchor":"status"')]) {
    assert.throws(() => clarificationReply(bad, 'keep'));
  }
  assert.deepEqual(clarificationReply(Object.assign(Object.create(null), question), 'keep'), expected);
  for (const delta of [{ turn: 'new' }, { anchor: 'receipt' }, { mode: 'direct' },
    { caseId: 'other' }, { baseline: after.fingerprint }, { observed: before.fingerprint }]) {
    const other = open(delta);
    assert.throws(() => other.finish(send(handle, 'clarify'), host), /canonical reply/);
  }
});

test('invalid context, non-data questions and wrong-mode replies are rejected', () => {
  for (const delta of [
    { caseId: 'Bad' }, { baseline: true }, { observed: 'F'.repeat(64) }, { observed: undefined },
    { observed: false }, { turn: 'x'.repeat(49) }, { turn: 'Upper' },
    { turn: 'zero\n' }, { turn: ['lower'] }, { turn: '' }, { mode: 'binary' }, { anchor: 'both' },
    { anchor: 'clarify' }, { anchor: 'other' },
  ]) assert.throws(() => open(delta));
  const q = open({ turn: 'x'.repeat(48) }).question;
  let reads = 0;
  for (const bad of [
    null, true, [], {}, { ...q, turn: 'BAD' }, { ...q, mode: 'other' }, { ...q, format: 'other' },
    { ...q, grant: 'both' }, { ...q, [Symbol()]: false }, { ...q, get turn() { reads++; return q.turn; } },
    Object.defineProperty({ ...q }, 'mode', { enumerable: false }),
    new Proxy(q, { ownKeys() { reads++; return Reflect.ownKeys(q); } }),
    Object.create(q), { ...q, anchor: 'both' },
  ]) assert.throws(() => clarificationReply(bad, 'keep'));
  assert.equal(reads, 0);
  for (const choice of ['status', 'receipt', 'both', 'Keep', true, ['keep'], null]) {
    assert.throws(() => clarificationReply(q, choice));
  }
  assert.throws(() => clarificationReply(open({ mode: 'direct' }).question, 'switch'));
});

test('both modes and anchors select the exact projection for every confirmation and grant', () => {
  const direct = { status: 'status', receipt: 'receipt', both: 'both', clarify: 'clarify' };
  for (const anchor of ['status', 'receipt']) {
    const other = anchor === 'status' ? 'receipt' : 'status';
    const focused = { keep: anchor, switch: other, add: 'both', clarify: 'clarify' };
    for (const [mode, choices] of Object.entries({ direct, focused })) {
      for (const [choice, selected] of Object.entries(choices)) {
        for (const confirmed of Object.keys(direct)) {
          for (const grant of ['none', 'status', 'receipt', 'both']) {
            const h = open({ mode, anchor });
            const calls = [];
            const wire = Buffer.from(send(h, choice) + '\n');
            const result = h.finish(wire, {
              state: 'active', grant, confirmed,
              load() { calls.push('load'); return host.load(); },
              latest() { calls.push('latest'); return host.latest(); },
            });
            const outcome = selected === 'clarify' ? 'clarify' : selected !== confirmed ? 'mismatch' :
              grant === 'both' || grant === selected ? 'answered' : 'denied';
            const answer = outcome === 'answered' ? values[selected] : null;
            assert.deepEqual(result, { outcome, answer });
            assert.throws(() => h.finish(wire, host), /closed/);
            assert.deepEqual(calls, answer ? ['load', 'latest'] : []);
          }
        }
      }
    }
  }
});

test('terminal state, uncertainty and disagreement never inspect evidence readers', () => {
  for (const outcome of ['cancelled', 'unsupported', 'replaced', 'skipped', 'clarify', 'mismatch']) {
    const h = open();
    const state = ['clarify', 'mismatch'].includes(outcome) ? 'active' : outcome;
    const wire = state === 'active' ? send(h, outcome === 'clarify' ? 'clarify' : 'add') : null;
    assert.deepEqual(h.finish(wire, {
      state, confirmed: 'status', grant: 'both',
      get load() { assert.fail('load inspected'); },
      get latest() { assert.fail('latest inspected'); },
    }), { outcome, answer: null });
    assert.throws(() => h.finish(send(h, 'keep'), host), /closed/);
  }
  for (const delta of [{ confirmed: 'keep' }, { grant: 'clarify' }, { state: 'pending' }]) {
    assert.throws(() => open().finish(null, { ...host, state: 'cancelled', ...delta }));
  }
});

test('invalid wire consumes the turn without authorizing a new reply', () => {
  const good = send(open(), 'keep');
  const obj = JSON.parse(good);
  for (const wire of [
    obj, null, undefined, 0, ' '.repeat(513), new Uint8Array(513), Buffer.from([255]),
    ' ' + good, '\uFEFF' + good, good + '\r\n', good + '\n\n',
    good.replace('"keep"', '"keep","choice":"keep"'),
    good.replace('"keep"', '"ke\\u0065p"'),
    encodeChallenge({ ...obj, grant: 'both' }), encodeChallenge({ ...obj, choice: 'status' }),
    JSON.stringify({ question: obj.question, choice: obj.choice, format: obj.format }),
  ]) {
    const handle = open();
    assert.throws(() => handle.finish(wire, host));
    assert.throws(() => handle.finish(good, host), /closed/);
  }
  const bytes = new TextEncoder().encode(good);
  for (const wire of [good, good + '\n', bytes, Buffer.from(good)]) {
    assert.deepEqual(open().finish(wire, host), { outcome: 'answered', answer: status });
  }
});

test('the first call closes the handle before getters, callbacks and exceptions', () => {
  const wire = send(open(), 'keep');
  const h = open();
  const again = () => assert.throws(() => h.finish(wire, host), /closed/);
  const result = h.finish(wire, {
    ...host,
    get state() { again(); return 'active'; },
    load() { again(); return host.load(); },
    latest() { again(); return host.latest(); },
  });
  assert.deepEqual(result, { outcome: 'answered', answer: status });
  for (const bad of [undefined, { ...host, get state() { throw new Error('state absent'); } },
    { ...host, latest: async () => null }, { ...host, load() { throw new Error('no data'); } },
    { ...host, latest: () => 'wrong' }, { ...host, load: () => [after, before] }]) {
    const handle = open();
    assert.throws(() => handle.finish(wire, bad));
    assert.throws(() => handle.finish(wire, host), /closed/);
  }
});

test('a change or missing head after confirmation withholds the evidence', () => {
  for (const [head, outcome] of [[before.fingerprint, 'superseded'], [null, 'unavailable']]) {
    const handle = open();
    const got = handle.finish(send(handle, 'keep'), { ...host, latest: () => head });
    assert.deepEqual(got, { outcome, answer: null });
    assert.throws(() => handle.finish(send(handle, 'keep'), host), /closed/);
  }
});

test('loading an updated pair with a matching latest fingerprint still expires the question', () => {
  const h = open({ observed: before.fingerprint });
  const calls = [];
  const result = h.finish(send(h, 'keep'), {
    ...host,
    load() { calls.push('load'); return [before, after]; },
    latest() { calls.push('latest'); return after.fingerprint; },
  });
  assert.deepEqual(calls, ['load', 'latest']);
  assert.deepEqual(result, { outcome: 'superseded', answer: null });
  assert.throws(() => h.finish(send(h, 'keep'), host), /closed/);
});

test('a denied grant still requires synchronous reader functions', () => {
  for (const name of ['load', 'latest']) {
    for (const bad of [undefined, async () => null, function* () {}, async function* () {}]) {
      const h = open();
      assert.throws(() => h.finish(send(h, 'keep'), { ...host, grant: 'none', [name]: bad }));
    }
  }
});
