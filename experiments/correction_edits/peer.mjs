/** Replay the two journal frames using the host pins supplied separately. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from '../../integrations/node/challenge.mjs';
import { verifyCorrectionChange as verify } from '../../integrations/node/correction-edit.mjs';
import { Journal } from '../../integrations/node/journal.mjs';

function check({ policy, receiver, opening, closing, initial, delta, packet, edit, queue }) {
  const empty = new Journal({ policy, receiver });
  const before = empty.apply(Buffer.from(initial, 'hex'), { target: opening });
  const after = before.apply(Buffer.from(delta, 'hex'), { target: closing });
  const data = Buffer.from(packet);
  const result = verify(data, before, after, edit, queue, 1);
  assert.equal(encodeChallenge(result), packet);
  assert.throws(() => verify(data, before, before, edit, queue, 1));
  assert.throws(() => verify(data, before, after, edit, queue, 2));
  assert.throws(() => verify(data, before, after, { ...edit, evidence: 'Different' }, queue, 1));
  return result.status;
}

console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(check)));
