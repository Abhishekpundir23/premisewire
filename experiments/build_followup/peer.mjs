/** Reproduce each oracle plan and answer with local Node.js lookups. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { pinBuild } from '../../integrations/node/build-review.mjs';
import { explainBuild } from '../../integrations/node/build-explanation.mjs';
import {
  answerBuildFollowup, planBuildFollowup, verifyBuildFollowup, verifyBuildFollowupAnswer,
} from '../../integrations/node/build-followup.mjs';

const records = JSON.parse(readFileSync(0, 'utf8'));
let verified = 0, rejected = 0;
for (const { name, series, modes, trials } of records) {
  const host = pinBuild(...series, modes);
  const explanation = Buffer.from(encode(explainBuild(...series, host)));
  for (const t of trials) {
    let reads = '', replace;
    const reader = (id, row) => () => {
      reads += id;
      return reads === replace ? { ...row, revision: row.revision + 1 } : row;
    };
    function checkReads(sequence) {
      assert.equal(reads, sequence, name);
      reads = '';
    }
    const args = [Buffer.from(t.first), explanation, ...series, host, t.grant, reader('1', t.row)];
    const plan = Buffer.from(t.plan);
    assert.equal(encode(planBuildFollowup(...args)), t.plan, name);
    checkReads('1');
    assert.equal(encode(verifyBuildFollowup(plan, ...args)), t.plan, name);
    checkReads('1');

    const full = [plan, ...args, t.next_grant, reader('2', t.next_row)];
    const verify = () => verifyBuildFollowupAnswer(Buffer.from(t.result), ...full);
    assert.equal(encode(answerBuildFollowup(...full)), t.result, name);
    checkReads('121');
    assert.equal(encode(verify()), t.result, name);
    checkReads('121');
    verified++;
    for (replace of ['1', '12', '121']) {
      assert.throws(verify);
      checkReads(replace);
      rejected++;
    }
  }
}
console.log(encode({ verified, rejected }));
