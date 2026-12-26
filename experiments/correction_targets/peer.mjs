/** Reconstruct each synthetic conversation and return independently checked Node packets. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import {
  checkCorrectionTarget, verifyCorrectionTarget,
} from '../../integrations/node/correction-target.mjs';
import { Journal } from '../../integrations/node/journal.mjs';

const reject = fn => assert.throws(fn, error => error.constructor === Error);

function compare({ policy, receiver, pin, update, writer, request, proposals }) {
  const empty = new Journal({ policy, receiver });
  const frame = Buffer.from(update, 'hex');
  assert.equal(frame.toString('hex'), update);
  const journal = empty.apply(frame, { target: pin });
  assert.notEqual(journal.pin, empty.pin);
  const latest = () => ({ pin, writer, generation: 1 });
  const renewed = () => ({ pin, writer, generation: 2 });
  const stale = () => ({ pin: empty.pin, writer, generation: 1 });

  return proposals.map(({ target, packet }) => {
    const inputs = [journal, request, target, writer];
    if (packet === null) {
      reject(() => checkCorrectionTarget(...inputs, latest));
      return null;
    }
    const result = checkCorrectionTarget(...inputs, latest);
    const encoded = encode(result);
    assert.equal(encoded, packet);
    const data = Buffer.from(packet);
    assert.deepEqual(verifyCorrectionTarget(data, ...inputs, latest), result);
    reject(() => verifyCorrectionTarget(data, ...inputs, renewed));
    reject(() => verifyCorrectionTarget(data, ...inputs, () => null));
    reject(() => verifyCorrectionTarget(data, empty, request, target, writer, stale));
    return encoded;
  });
}

const conversations = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(conversations.map(compare)));
