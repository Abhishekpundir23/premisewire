/** Rebuild both journals and exchange canonical menus and replies without the study labels. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import {
  correctionChoices, verifyCorrectionChoices, answerCorrectionChoices, verifyCorrectionChoice,
} from '../../integrations/node/correction-choices.mjs';
import { Journal } from '../../integrations/node/journal.mjs';

const reject = fn => assert.throws(fn, error => error.constructor === Error);

function compare({ policy, receiver, pin, update, writer, request, afterPin, afterUpdate, screens }) {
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
  const stale = [[journal, () => null], [journal, grant(journal, 2)], [corrected, grant(corrected, 1)]];
  assert.deepEqual(screens.map(screen => screen.view).sort(), ['all', 'short']);

  return screens.map(({ view, menu, replies, invalid }) => {
    const options = [writer, view, grant(journal, 1)];
    const shown = correctionChoices(journal, request, ...options);
    const encoded = encode(shown);
    assert.equal(encoded, menu);
    const local = Buffer.from(encoded), received = Buffer.from(menu);
    assert.deepEqual(verifyCorrectionChoices(received, journal, request, ...options), shown);
    for (const bad of invalid) {
      reject(() => answerCorrectionChoices(received, journal, request, bad, ...options));
    }

    const answers = replies.map(({ selection, reply }) => {
      const result = answerCorrectionChoices(local, journal, request, selection, ...options);
      const text = encode(result);
      assert.equal(text, reply);
      const bytes = Buffer.from(reply);
      assert.deepEqual(verifyCorrectionChoice(bytes, received, journal, request, selection, ...options), result);
      const swap = selection === null ? shown.choices[0] : null;
      reject(() => verifyCorrectionChoice(bytes, received, journal, request, swap, ...options));
      for (const [log, latest] of stale) {
        const args = [received, log, request, selection, writer, view, latest];
        reject(() => answerCorrectionChoices(...args));
        reject(() => verifyCorrectionChoice(bytes, ...args));
      }
      return text;
    });
    return { menu: encoded, replies: answers };
  });
}

const cases = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(compare)));
