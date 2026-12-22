/** Replay each Python packet using the Node.js reader and check four refusals. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { pinBuild } from '../../integrations/node/build-review.mjs';
import {
  explainBuild, verifyBuildExplanation,
} from '../../integrations/node/build-explanation.mjs';

const { rows } = JSON.parse(readFileSync(0, 'utf8'));
let rejected = 0;
function reject(call) {
  assert.throws(call);
  rejected++;
}

for (const { name, left, right, modes, context, packet } of rows) {
  const host = pinBuild(left, right, modes);
  assert.equal(encode(host), encode(context), name);
  assert.equal(encode(explainBuild(left, right, host)), packet, name);
  const wire = Buffer.from(packet);
  const verify = (data, expected = host) => verifyBuildExplanation(data, left, right, expected);
  assert.equal(encode(verify(wire)), packet, name);

  const wrong = JSON.parse(packet);
  wrong.exact.shared++;
  reject(() => verify(Buffer.from(encode(wrong))));
  const modified = JSON.parse(packet);
  if (modified.question) modified.question.jobs.reverse();
  else modified.reason = modified.reason ? null : { kind: 'missing' };
  reject(() => verify(Buffer.from(encode(modified))));
  reject(() => verify(Buffer.from(packet + '\n')));
  const other = structuredClone(host);
  other.left.mode = host.left.mode === 'commits' ? 'snapshots' : 'commits';
  reject(() => verify(wire, other));
}
console.log(encode({ verified: rows.length, rejected }));
