/** Rebuild the explanation, answer and archive checks locally for each Python trial. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { pinBuild } from '../../integrations/node/build-review.mjs';
import { explainBuild } from '../../integrations/node/build-explanation.mjs';
import { answerBuild, verifyBuildAnswer } from '../../integrations/node/build-answer.mjs';

const records = JSON.parse(readFileSync(0, 'utf8'));
let verified = 0, rejected = 0;
function reject(call) {
  assert.throws(call);
  rejected++;
}

for (const { name, series, modes, trials } of records) {
  const host = pinBuild(...series, modes);
  const report = explainBuild(...series, host);
  const explanation = Buffer.from(encode(report));
  const side = report.question.side === 'left' ? 0 : 1;
  const fresh = series.slice();
  fresh[side] = [...series[side], series[side].at(-1)];
  const next = pinBuild(...fresh, modes);
  const later = explainBuild(...fresh, next);
  assert.deepEqual(later.exact, report.exact, name);
  assert.notEqual(later.context, report.context, name);
  let opened = false;
  reject(() => verifyBuildAnswer(Buffer.from(trials[0].packet), explanation,
    ...fresh, next, trials[0].grant, () => { opened = true; return trials[0].row; }));
  assert.equal(opened, false, name);

  for (const { row, grant, packet } of trials) {
    let reads = 0;
    const lookup = () => { reads++; return row; };
    const issued = answerBuild(explanation, ...series, host, grant, lookup);
    assert.equal(encode(issued), packet, name);
    assert.equal(reads, 1, name);
    const wire = Buffer.from(packet);
    const actual = verifyBuildAnswer(wire, explanation, ...series, host, grant, lookup);
    assert.equal(encode(actual), packet, name);
    assert.equal(reads, 2, name);
    verified++;

    const answer = actual.answer === 'before' ? 'after' : 'before';
    const updated = { ...report.outcomes[answer], verdict: actual.original.verdict };
    const wrong = Buffer.from(encode({ ...actual, answer, updated }));
    reject(() => verifyBuildAnswer(wrong, explanation, ...series, host, grant, lookup));
    reject(() => verifyBuildAnswer(wire, explanation, ...series, host, grant,
      () => ({ ...row, revision: row.revision + 1 })));
  }
}
console.log(encode({ verified, rejected }));
