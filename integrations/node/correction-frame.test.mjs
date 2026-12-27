import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { packCorrectionSubmission as pack, unpackCorrectionSubmission as unpack } from './correction-frame.mjs';
import { correctionSubmission, readCorrectionSubmission } from './correction-submission.mjs';

const digest = '00ab11ff'.repeat(8);
const wire = value => Buffer.from(encode(value));
const refuse = fn => assert.throws(fn, e => e.constructor === Error && !e.message.includes('private'));
const hex = value => Buffer.from(value, 'hex');
const bytes = (conversation, stage, selection, hash = digest) => {
  const reply = stage === 'expanded'
    ? { format: 'premisewire/expanded-choice/1', display: hash, selection }
    : { format: 'premisewire/correction-choice/1', menu: hash, selection };
  return wire(correctionSubmission(wire(reply), conversation, stage));
};

test('PWS1 layout preserves all 32 digest bytes and the big-endian assertion sequence', () => {
  for (const [stage, selection, prefix, suffix] of [
    ['short', null, '50575331000171', '00'],
    ['short', 'all', '50575331000171', 'ff'],
    ['short', 'qa:1', '50575331000171', '0271610001'],
    ['all', 'a:258', '50575331010171', '01610102'],
    ['expanded', 'qa:2048', '50575331020171', '0271610800'],
  ]) {
    const json = bytes('q', stage, selection);
    const binary = hex(prefix + digest + suffix);
    assert.deepEqual(pack(json, 'q', stage), binary);
    assert.deepEqual(unpack(binary, 'q', stage), json);
  }
});

test('canonical round trips for boundary lengths and copied typed array inputs', () => {
  const longest = 'z_' + 'a-0'.repeat(15) + 'z';
  let min = Infinity, max = 0;
  for (const name of ['q', 'desk_01-a', longest]) {
    for (const stage of ['short', 'all', 'expanded']) {
      for (const choice of [null, 'a:1', longest + ':2048', ...(stage === 'short' ? ['all'] : [])]) {
        const json = bytes(name, stage, choice);
        const source = new Uint8Array(json);
        const encoded = pack(source, name, stage);
        source.fill(0);
        const delivered = new Uint8Array(encoded);
        const decoded = unpack(delivered, name, stage);
        delivered.fill(0);
        assert.ok(Buffer.isBuffer(encoded) && Buffer.isBuffer(decoded));
        assert.deepEqual(decoded, json);
        assert.deepEqual(pack(decoded, name, stage), encoded);
        min = Math.min(min, encoded.length);
        max = Math.max(max, encoded.length);
      }
    }
  }
  assert.deepEqual([min, max], [40, 137]);
});

const json = bytes('q', 'short', 'qa:1');
const frame = pack(json, 'q', 'short');

test('the host must choose the codec and supply the exact conversation and stage', () => {
  for (const [fn, raw, other, limit] of [[pack, json, frame, 1024], [unpack, frame, json, 137]]) {
    refuse(() => fn(raw, 'q'));
    refuse(() => fn(raw, 'q', 'short', undefined));
    for (const bad of ['other', 'all', 'expanded', 'private', undefined, null, 0, ['q'], new String('short')]) {
      refuse(() => fn(raw, bad, 'short'));
      refuse(() => fn(raw, 'q', bad));
    }
    for (const bad of [other, raw.toString(), new Proxy(raw, {}), null, new Uint16Array(12),
      Buffer.alloc(0), Buffer.alloc(limit + 1), Buffer.from('private')]) {
      refuse(() => fn(bad, 'q', 'short'));
    }
  }
  const reply = readCorrectionSubmission(json, 'q', 'short');
  for (const bad of [reply, Buffer.from(json + '\n'), Buffer.from('{"reply":{},' + json.toString().slice(1)),
    wire({ ...JSON.parse(json), extra: 5 }), Buffer.from(json.toString().replace('qa:1', 'qa:01'))]) {
    refuse(() => pack(bad, 'q', 'short'));
  }
});

test('reject bad headers, truncated or concatenated frames, lengths and non-ASCII names', () => {
  const reject = data => refuse(() => unpack(data, 'q', 'short'));
  for (let i = 0; i < frame.length; i++) reject(frame.subarray(0, i));
  reject(Buffer.concat([frame, frame]));
  reject(Buffer.concat([frame, Buffer.of(0)]));
  for (const [offset, value] of [
    [0, 0xd0], [3, 0x32], [4, 3], [4, 255], [5, 0], [5, 49], [5, 48], [5, 255],
    [6, 0xf1], [39, 1], [39, 3], [39, 0], [39, 255], [40, 0xf1], [40, 0x51], [41, 0x3a],
  ]) {
    const altered = Buffer.from(frame);
    altered[offset] = value;
    reject(altered);
  }
  const highBit = Buffer.from(frame);
  highBit[6] = 0xf1;
  refuse(() => unpack(highBit, 'ñ', 'short'));
  for (const end of ['01', '01610000', '01610801', '0161ffff',
    '31' + '61'.repeat(49) + '0001', 'fe', 'ff00', '0000']) {
    reject(hex('50575331000171' + digest + end));
  }
  for (const [stage, tag] of [['all', '01'], ['expanded', '02']]) {
    refuse(() => unpack(hex('50575331' + tag + '0171' + digest + 'ff'), 'q', stage));
  }
});

test('a well-formed change survives decoding and still requires separate verification', () => {
  const altered = Buffer.from(frame);
  altered[7] = 0x80;
  altered[altered.length - 1] = 2;
  const decoded = unpack(altered, 'q', 'short');
  assert.deepEqual(decoded, bytes('q', 'short', 'qa:2', '80' + digest.slice(2)));
  assert.notDeepEqual(decoded, json);
});
