/** The peer already has permission for the full synthetic history. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { verifyCorrectionPanel } from '../../integrations/node/correction-panel.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

const counts = { panels: 0, answers: 0, empty: 0, refused: 0 };
for (const item of JSON.parse(readFileSync(0, 'utf8'))) {
  const journal = new Journal({ policy: item.policy, receiver: 'desk' });
  const current = journal.apply(Buffer.from(item.history, 'hex'), { target: item.pin });
  const grants = item.approvals.map(a => ({
    correction: createHash('sha256').update(a.packet).digest('hex'),
    after: a.closing, goal: JSON.parse(a.packet).goal,
  }));
  const keys = grants.map(g => g.correction);
  const n = keys.length;
  const approvals = new Map();

  function approval(key) {
    if (!approvals.has(key)) {
      const a = item.approvals[keys.indexOf(key)];
      const before = journal.apply(Buffer.from(a.initial, 'hex'), { target: a.opening });
      const after = before.apply(Buffer.from(a.delta, 'hex'), { target: a.closing });
      approvals.set(key, { before, after, data: Buffer.from(a.packet), edit: a.edit,
        reviewId: a.reviewId, generation: a.generation });
    }
    return approvals.get(key);
  }

  for (const { method, mask, packet } of item.cases) {
    const width = { whole: n, four: 4, independent: 1 }[method];
    const denied = i => [false, true, i === 0, i < 4, i % 4 === 0, i % 2 === 0][mask];
    const sections = [], allowed = [];
    for (let start = 0; start < n; start += width) {
      const section = keys.slice(start, start + width);
      sections.push(section);
      if (!section.some((_, i) => denied(start + i))) {
        for (let i = start; i < start + width; i++) {
          allowed.push({ ...grants[i], generation: mask + 1 });
        }
      }
    }
    if (!allowed.length) {
      assert.equal(packet, '');
      counts.empty++;
      continue;
    }
    const local = { scope: 'correction-group', receiver: 'desk', pin: current.pin, grants: allowed };
    const opened = [];
    const verify = (wire, latest) => verifyCorrectionPanel(
      Buffer.from(wire), sections, current, latest, key => {
        opened.push(key);
        return approval(key);
      });
    const result = verify(packet, () => local);
    assert.deepEqual(opened, allowed.map(g => g.correction));
    assert.equal(encode(result), packet);
    counts.panels++;
    counts.answers += allowed.length;

    const altered = structuredClone(result);
    altered.answers[0].support++;
    const renewed = structuredClone(local);
    renewed.grants[0].generation++;
    let calls = 0;
    for (const [wire, latest] of [
      [encode(altered), () => local],
      [packet, () => ++calls === 3 ? renewed : local],
      [packet, () => ({ ...local, grants: allowed.slice(width) })],
    ]) {
      assert.throws(() => verify(wire, latest), /Current correction panel unavailable/);
      counts.refused++;
    }
    assert.equal(calls, 3);
  }
}
console.log(JSON.stringify(counts));
