/** Replay selected pairs with the public reader, using the same host inputs. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pinBuild, verifyBuildReview } from '../../integrations/node/build-review.mjs';
import { encodeChallenge } from '../../integrations/node/challenge.mjs';

const examples = JSON.parse(readFileSync(0, 'utf8'));
for (const [left, right, options, packet] of examples) {
  const expected = pinBuild(left, right, options);
  const checked = verifyBuildReview(Buffer.from(packet), left, right, expected);
  assert.equal(encodeChallenge(checked), packet);
}
console.log(examples.length);
