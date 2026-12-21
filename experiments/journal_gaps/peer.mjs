import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { analyzeGaps, verifyGapAnalysis } from '../../integrations/node/journal-gaps.mjs';

const rows = JSON.parse(readFileSync(0, 'utf8'));
for (const { policy, goal, left, right, pins, packet } of rows) {
  const desk = ({ receiver, update }, target) =>
    new Journal({ policy, receiver }).apply(Buffer.from(update, 'hex'), { target });
  const args = [desk(left, pins.left_target), desk(right, pins.right_target), goal, pins];
  const bytes = Buffer.from(packet);
  const expected = analyzeGaps(...args);
  assert.deepEqual(Buffer.from(encodeChallenge(expected)), bytes);
  assert.deepEqual(verifyGapAnalysis(bytes, ...args), expected);
}
console.log(rows.length);
