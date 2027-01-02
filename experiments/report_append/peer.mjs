/** Rebuild each host decision from a separately authorized synthetic journal. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { answerReport, reportMenu } from '../../integrations/node/report-menu.mjs';
import { answerFocus, reportFocus } from '../../integrations/node/report-focus.mjs';

import { appendReports, answerAppend } from '../../integrations/node/report-append.mjs';

const counts = { views: 0, expanded: 0, answers: 0, declines: 0, stale: 0, blocked: 0 };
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

  for (const { question, turn, first, extra, target, answer, stale } of item.runs) {
    const host = [question, turn, ...args];
    const saved = Buffer.from(first);
    if (stale) {
      assert.throws(() => appendReports(saved, ...host), /Current report unavailable/);
      counts.blocked++;
      assert.throws(() => answerAppend(saved, Buffer.from(extra), null, ...host), /Current report unavailable/);
      counts.stale++;
      continue;
    }
    const focus = reportFocus(...host);
    assert.equal(encode(focus), first);
    const names = focus.rows.map(row => [focus.prefix, row, focus.suffix].filter(Boolean).join(' '));
    const full = reportMenu(...host);
    const result = answerReport(Buffer.from(encode(full)), target, ...host);
    assert.deepEqual(result, answer);
    counts.views++;
    if (answer === null) counts.declines++;
    else counts.answers++;
    assert.equal(focus.more, extra !== null);
    if (focus.more) {
      const addition = appendReports(saved, ...host);
      assert.equal(encode(addition), extra);
      assert.deepEqual(addition.labels, full.labels.filter(x => !names.includes(x)));
      const order = names.concat(addition.labels);
      const pair = target === null ? null : [order.indexOf(target) + 1, target];
      assert.deepEqual(answerAppend(saved, Buffer.from(extra), pair, ...host), answer);
      if (target !== null && !names.includes(target)) {
        assert.throws(() => answerFocus(saved, target, ...host), /Current report unavailable/);
      }
      counts.expanded++;
    }
  }
}
console.log(JSON.stringify(counts));
