/** Compare canonical JSON and binary bytes in both directions without inferring a route. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  packCorrectionSubmission as pack, unpackCorrectionSubmission as unpack,
} from '../../integrations/node/correction-frame.mjs';

function compare({ conversation, stage, envelope, frame }) {
  const original = Buffer.from(envelope);
  const received = Buffer.from(frame, 'hex');
  assert.equal(received.toString('hex'), frame);
  const encoded = pack(original, conversation, stage);
  const restored = unpack(received, conversation, stage);
  assert.deepEqual(encoded, received);
  assert.deepEqual(restored, original);
  const other = conversation === 'other' ? 'alternate' : 'other';
  const wrongStage = stage === 'short' ? 'all' : 'short';
  const reject = fn => assert.throws(fn, error => error.constructor === Error);
  reject(() => unpack(received, other, stage));
  reject(() => unpack(received, conversation, wrongStage));
  reject(() => unpack(received.subarray(0, -1), conversation, stage));
  reject(() => unpack(Buffer.concat([received, Buffer.of(0)]), conversation, stage));
  return { frame: encoded.toString('hex'), envelope: restored.toString('utf8') };
}

const cases = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(compare)));
