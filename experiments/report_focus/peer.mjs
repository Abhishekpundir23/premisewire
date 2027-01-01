/** Rebuild each host decision from a separately authorized synthetic journal. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { answerReport, reportMenu } from '../../integrations/node/report-menu.mjs';
import { answerFocus, expandReport, reportFocus } from '../../integrations/node/report-focus.mjs';

const counts = { offers: 0, answers: 0, declined: 0, stale: 0, blocked: 0 };
for (const item of JSON.parse(readFileSync(0, 'utf8'))) {
  const journal = new Journal({ policy: item.policy, receiver: 'desk' });
  const current = journal.apply(Buffer.from(item.history, 'hex'), { target: item.pin });
  const state = { scope: 'correction-group', receiver: 'desk', pin: current.pin, grants: item.grants };
  const allowed = state.grants.map(g => g.correction);
  const records = new Map();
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
    assert.ok(allowed.includes(key));
    return records.get(key);
  };
  const args = [Buffer.from(item.panel), current, item.catalog, () => state, resolve];

  for (const { question, turn, menu, focus, selection, answer, old } of item.runs) {
    const host = [question, turn, ...args];
    const offer = reportFocus(...host);
    assert.equal(encode(offer), focus);
    const saved = Buffer.from(focus);
    assert.equal(encode(reportMenu(...host)), menu);
    assert.equal(encode(expandReport(saved, ...host)), menu);
    counts.offers++;
    const full = answerReport(Buffer.from(menu), selection, ...host);
    assert.deepEqual(full, answer);
    if (full === null) counts.declined++;
    else counts.answers++;
    const names = offer.rows.map(r => [offer.prefix, r, offer.suffix].filter(Boolean).join(' '));
    if (selection === null || names.includes(selection)) {
      assert.deepEqual(answerFocus(saved, selection, ...host), answer);
    } else {
      assert.throws(() => answerFocus(saved, selection, ...host), /Current report unavailable/);
    }
    if (old !== null) {
      assert.throws(() => answerFocus(Buffer.from(old), null, ...host), /Current report unavailable/);
      counts.stale++;
      assert.throws(() => expandReport(Buffer.from(old), ...host), /Current report unavailable/);
      counts.blocked++;
    }
  }
}
console.log(JSON.stringify(counts));
