/** Verify the original group and reject three independent changes. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { verifyCorrectionGroup } from '../../integrations/node/correction-group.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

let groups = 0, answers = 0, refused = 0;
for (const item of JSON.parse(readFileSync(0, 'utf8'))) {
  const journal = new Journal({ policy: item.policy, receiver: 'desk' });
  const current = journal.apply(Buffer.from(item.history, 'hex'), { target: item.pin });
  const approvals = item.approvals.map(a => {
    const before = journal.apply(Buffer.from(a.initial, 'hex'), { target: a.opening });
    const after = before.apply(Buffer.from(a.delta, 'hex'), { target: a.closing });
    return { before, after, data: Buffer.from(a.packet), edit: a.edit,
      reviewId: a.reviewId, generation: a.generation };
  });
  const verify = (packet, latest) =>
    verifyCorrectionGroup(Buffer.from(packet), approvals, current, latest);
  const valid = () => item.grant;
  const result = verify(item.packet, valid);
  assert.equal(encode(result), item.packet);
  answers += result.answers.length;
  groups++;
  const changed = structuredClone(item.grant);
  changed.grants[0].generation++;
  const altered = structuredClone(result);
  altered.answers[0].support++;
  const swapped = structuredClone(result);
  swapped.answers.reverse();
  for (const [packet, latest] of [
    [item.packet, () => changed], [encode(altered), valid], [encode(swapped), valid],
  ]) {
    assert.throws(() => verify(packet, latest), /Current correction group unavailable/);
    refused++;
  }
}
console.log(JSON.stringify({ groups, answers, refused }));
