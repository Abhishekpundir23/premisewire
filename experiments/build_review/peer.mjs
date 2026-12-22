/** Cross-check the paired report and refusal cases using independently rebuilt histories. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pinBuild, reviewBuild, verifyBuildReview } from '../../integrations/node/build-review.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

const { rows, invalid } = JSON.parse(readFileSync(0, 'utf8'));
let rejected = 0;
function reject(fn) {
  assert.throws(fn);
  rejected++;
}

for (const { name, left, right, modes, context, packet } of rows) {
  const host = pinBuild(left, right, modes);
  assert.equal(encode(host), encode(context), name);
  assert.equal(encode(reviewBuild(left, right, host)), packet, name);
  const wire = Buffer.from(packet);
  const verify = (data, a = left, expected = host) => verifyBuildReview(data, a, right, expected);
  assert.equal(encode(verify(wire)), packet, name);

  const altered = JSON.parse(packet);
  altered.exact.shared++;
  assert.throws(() => verify(Buffer.from(encode(altered))));
  const wrong = JSON.parse(packet);
  const verdict = wrong.analysis.verdict;
  verdict.result = verdict.result === 'same' ? 'different' : 'same';
  reject(() => verify(Buffer.from(encode(wrong))));
  reject(() => verify(Buffer.from(packet + '\n')));
  const changed = structuredClone(host);
  changed.left.mode = host.left.mode === 'commits' ? 'snapshots' : 'commits';
  reject(() => verify(wire, left, changed));
  reject(() => verify(wire, left.toReversed()));
  if (name === 'replays') reject(() => verify(wire, left.slice(1)));
}
for (const [, left, right] of invalid) reject(() => pinBuild(left, right));
console.log(encode({ verified: rows.length, rejected, altered_exact: rows.length }));
