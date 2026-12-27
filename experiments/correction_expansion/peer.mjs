/** Compare two locally rebuilt displays and every legal reply, without study labels. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { correctionChoices, answerCorrectionChoices } from '../../integrations/node/correction-choices.mjs';
import {
  expandCorrectionChoices as expand, answerExpandedChoices as answer, verifyExpandedChoice as verify,
} from '../../integrations/node/correction-expansion.mjs';
import { Journal } from '../../integrations/node/journal.mjs';

const reject = fn => assert.throws(fn, error => error.constructor === Error);

function compare({ policy, receiver, pin, update, writer, request, afterPin, afterUpdate,
  menu, more, display, answers, invalid }) {
  const opening = new Journal({ policy, receiver });
  function load(hex, target) {
    const frame = Buffer.from(hex, 'hex');
    assert.equal(frame.toString('hex'), hex);
    return opening.apply(frame, { target });
  }
  const journal = load(update, pin), corrected = load(afterUpdate, afterPin);
  assert.notEqual(journal.pin, corrected.pin);
  const grant = (log, generation) => () => ({
    pin: log.pin, writer, generation, scope: 'correction-choices',
  });
  const latest = grant(journal, 1);
  const stale = [[journal, () => null], [journal, grant(journal, 2)], [corrected, grant(corrected, 1)]];
  const short = [writer, 'short', latest];
  const generated = encode(correctionChoices(journal, request, ...short));
  assert.equal(generated, menu);
  assert.equal(encode(answerCorrectionChoices(Buffer.from(generated), journal, request, 'all', ...short)), more);

  const original = Buffer.from(menu), parent = Buffer.from(more);
  const inputs = [original, parent, journal, request];
  const local = expand(...inputs, writer, latest);
  const text = encode(local);
  assert.equal(text, display); // The other display is a comparison vector only.
  const retained = Buffer.from(text);
  const [first, second, ...tail] = local.choices;
  const reordered = Buffer.from(encode({ ...local, choices: [second, first, ...tail] }));
  reject(() => answer(reordered, ...inputs, null, writer, latest));
  for (const bad of new Set([...invalid, 'all'])) {
    reject(() => answer(retained, ...inputs, bad, writer, latest));
  }
  for (const [log, read] of stale) {
    reject(() => expand(original, parent, log, request, writer, read));
  }

  assert.equal(answers.length, local.choices.length + 1);
  assert.deepEqual(new Set(answers.map(row => row.selection)), new Set([...local.choices, null]));
  const replies = answers.map(({ selection, reply }) => {
    const args = [retained, ...inputs, selection, writer, latest];
    const result = answer(...args);
    const encoded = encode(result);
    assert.equal(encoded, reply);
    const bytes = Buffer.from(reply);
    assert.deepEqual(verify(bytes, ...args), result);
    const swap = selection === null ? first : null;
    reject(() => verify(bytes, retained, ...inputs, swap, writer, latest));
    reject(() => verify(parent, ...args));
    reject(() => expand(original, bytes, journal, request, writer, latest));
    for (const [log, read] of stale) {
      const changed = [retained, original, parent, log, request, selection, writer, read];
      reject(() => answer(...changed));
      reject(() => verify(bytes, ...changed));
    }
    return encoded;
  });
  return { display: text, replies };
}

const histories = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(histories.map(compare)));
