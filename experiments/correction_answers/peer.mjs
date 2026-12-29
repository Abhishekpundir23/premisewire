/** Replay synthetic views in memory. Print only the number checked. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import {
  verifyCorrectionAnswer, renderCorrectionAnswer,
} from '../../integrations/node/correction-answer.mjs';

let checked = 0;
for (const example of JSON.parse(readFileSync(0, 'utf8'))) {
  const { policy, receiver, opening, closing, initial, delta, packet, edit, queue, reads } = example;
  const before = new Journal({ policy, receiver }).apply(Buffer.from(initial, 'hex'), { target: opening });
  const after = before.apply(Buffer.from(delta, 'hex'), { target: closing });
  const saved = Buffer.from(reads[0].answer);
  for (const read of reads) {
    const current = after.apply(Buffer.from(read.delta, 'hex'), { target: read.pin });
    const args = [Buffer.from(packet), before, after, current, edit, queue, 1, () => read.grant];
    if (read.answer === null) {
      assert.throws(() => renderCorrectionAnswer(...args), /Current correction answer unavailable/);
    } else {
      const answer = verifyCorrectionAnswer(Buffer.from(read.answer), ...args);
      assert.equal(encode(answer), read.answer);
      assert.equal(renderCorrectionAnswer(...args), read.text);
    }
    if (read.answer !== reads[0].answer) {
      assert.throws(() => verifyCorrectionAnswer(saved, ...args), /Current correction answer unavailable/);
    }
    checked++;
  }
}
console.log(checked);
