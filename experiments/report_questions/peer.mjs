/** Rebuild each host decision from a separately authorized synthetic journal. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { answerReport, reportMenu } from '../../integrations/node/report-menu.mjs';

const counts = { menus: 0, answers: 0, declined: 0, stale: 0, changed: 0 };
for (const item of JSON.parse(readFileSync(0, 'utf8'))) {
  const journal = new Journal({ policy: item.policy, receiver: 'desk' });
  const current = journal.apply(Buffer.from(item.history, 'hex'), { target: item.pin });
  const state = { scope: 'correction-group', receiver: 'desk', pin: current.pin, grants: item.grants };
  const allowed = state.grants.map(g => g.correction);
  const records = new Map(), opened = [];
  for (const a of item.approvals) {
    const key = createHash('sha256').update(a.packet).digest('hex');
    if (!allowed.includes(key)) continue;
    assert.ok(!records.has(key));
    const before = journal.apply(Buffer.from(a.initial, 'hex'), { target: a.opening });
    const after = before.apply(Buffer.from(a.delta, 'hex'), { target: a.closing });
    records.set(key, { before, after, data: Buffer.from(a.packet), edit: a.edit,
      reviewId: a.reviewId, generation: a.generation });
  }
  assert.equal(records.size, allowed.length);
  const resolve = key => {
    opened.push(key);
    return records.get(key);
  };
  const args = [Buffer.from(item.panel), current, item.catalog, () => state, resolve];

  for (const { question, request, menu, selection, answer, stale } of item.runs) {
    assert.equal(encode(reportMenu(question, request, ...args)), menu);
    assert.deepEqual(opened.splice(0), allowed);
    counts.menus++;
    const read = (wire, turn) =>
      answerReport(Buffer.from(wire), selection, question, turn, ...args);
    const result = read(menu, request);
    assert.deepEqual(result, answer);
    assert.deepEqual(opened.splice(0), allowed);
    if (result === null) counts.declined++;
    else counts.answers++;

    for (const earlier of stale) {
      assert.throws(() => read(earlier, request), /Current report unavailable/);
      assert.deepEqual(opened.splice(0), allowed);
      counts.stale++;
    }
    const changed = (request[0] === '0' ? '1' : '0') + request.slice(1);
    assert.throws(() => read(menu, changed), /Current report unavailable/);
    assert.deepEqual(opened.splice(0), allowed);
    counts.changed++;
  }
}
assert.equal(counts.menus, counts.answers + counts.declined);
console.log(JSON.stringify(counts));
