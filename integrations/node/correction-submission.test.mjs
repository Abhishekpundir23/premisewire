import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import {
  correctionSubmission as wrap, readCorrectionSubmission as read,
} from './correction-submission.mjs';

const wire = obj => Buffer.from(encode(obj));
const digest = 'ab09'.repeat(16);
const name = 'desk_1-a';
const choice = { format: 'premisewire/correction-choice/1', menu: digest, selection: 'qa:1' };
const expanded = { format: 'premisewire/expanded-choice/1', display: digest, selection: 'qa:1' };
const submission = (reply, stage = 'short', conversation = name) =>
  ({ format: 'premisewire/correction-submission/1', conversation, stage, reply });
const refuse = fn => assert.throws(fn, e => e.constructor === Error && !e.message.includes('private'));

test('canonical submissions retain the original reply bytes and accept explicit null', () => {
  const longest = 'a'.repeat(48);
  for (const stage of ['short', 'all', 'expanded']) {
    for (const selection of [null, 'a:1', longest + ':2048', ...(stage === 'short' ? ['all'] : [])]) {
      const reply = { ...(stage === 'expanded' ? expanded : choice), selection };
      const raw = wire(reply);
      const envelope = wrap(new Uint8Array(raw), longest, stage);
      assert.deepEqual(envelope, submission(reply, stage, longest));
      const received = new Uint8Array(wire(envelope));
      const copy = read(received, longest, stage);
      received.fill(0);
      assert.ok(Buffer.isBuffer(copy));
      assert.deepEqual(copy, raw);
    }
  }
});

test('two routings can have identical replies but cannot be interchanged', () => {
  const raw = wire(choice);
  const a = wire(wrap(raw, 'a', 'short'));
  const b = wire(wrap(raw, 'b', 'short'));
  const c = wire(wrap(raw, 'a', 'all'));
  assert.deepEqual(read(a, 'a', 'short'), read(b, 'b', 'short'));
  assert.deepEqual(read(a, 'a', 'short'), read(c, 'a', 'all'));
  refuse(() => read(a, 'b', 'short'));
  refuse(() => read(b, 'a', 'short'));
  refuse(() => read(c, 'a', 'short'));
  refuse(() => read(a, 'a', 'all'));
});

test('strict host routes, arity and byte inputs', () => {
  for (const [fn, raw, limit] of [[wrap, wire(choice), 512], [read, wire(submission(choice)), 1024]]) {
    refuse(() => fn(raw, name));
    refuse(() => fn(raw, name, 'short', undefined));
    for (const bad of [undefined, null, true, 0, ['short'], new String('short'), '', 'private ',
      'Upper', '9first', 'a.b', 'é', 'a'.repeat(49), 'short\n']) {
      refuse(() => fn(raw, bad, 'short'));
      refuse(() => fn(raw, name, bad));
    }
    refuse(() => fn(raw, name, 'unknown'));
    for (const bad of [null, undefined, raw.toString(), new Proxy(raw, {}), new Uint16Array(2),
      Buffer.alloc(0), Buffer.alloc(limit + 1), Buffer.from('private {'), Buffer.from([0xff]),
      wire(null), wire(1), wire([]), wire({}), Buffer.from(raw + '\n'),
      Buffer.from('{"format":"private",' + raw.toString().slice(1)),
      Buffer.from(raw.toString().replace('qa:1', 'qa:\\u0031'))]) {
      refuse(() => fn(bad, name, 'short'));
    }
  }
});

test('both directions require the exact reply for the stage, including ID bounds', () => {
  for (const stage of ['short', 'all', 'expanded']) {
    const base = stage === 'expanded' ? expanded : choice;
    const digestField = stage === 'expanded' ? 'display' : 'menu';
    const { selection, ...missing } = base;
    for (const bad of [missing, stage === 'expanded' ? choice : expanded,
      { ...base, format: 'private' }, { ...base, extra: true },
      ...[false, [], {}, 0, '', 'qa', 'private:0', 'QA:1', 'qa:01', 'qa:1:2', 'qa:2049', 'a'.repeat(49) + ':1',
        'qa:١', 'qa:1\n', ...(stage === 'short' ? [] : ['all'])].map(id => ({ ...base, selection: id })),
      ...[false, null, [digest], digest.toUpperCase(), digest + 'a', digest.slice(1)].map(
        hash => ({ ...base, [digestField]: hash })),
    ]) {
      refuse(() => wrap(wire(bad), name, stage));
      refuse(() => read(wire(submission(bad, stage)), name, stage));
    }
  }
});

test('only the exact outer envelope is accepted', () => {
  const good = submission(choice);
  for (const change of [{ format: 'private' }, { extra: 1 }, { stage: 'all' }, { conversation: 'other' },
    { reply: null }, { reply: encode(choice) }, { reply: good }]) {
    refuse(() => read(wire({ ...good, ...change }), name, 'short'));
  }
  refuse(() => read(Buffer.from(encode(good).replace('"reply":{', '"reply":{"selection":null,')),
    name, 'short'));
  refuse(() => wrap(wire(good), name, 'short'));
  refuse(() => read(wire(choice), name, 'short'));
});
