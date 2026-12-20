/** Read synthetic fixtures from stdin. All reference checks stay outside the timers. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { Watch } from '../../integrations/node/watch.mjs';

const rows = JSON.parse(readFileSync(0, 'utf8'));
const methods = ['incremental', 'batch', 'auto'];

function setup(row) {
  const { goals, policy, receiver, plan, report, receipts, follow, closing } = row;
  const { since, target } = report;
  const empty = new Journal({ policy, receiver });
  const opening = empty.apply(Buffer.from(row.prefix, 'hex'), { target: since });
  const start = new Watch(opening, goals);
  const frame = Buffer.from(row.inline, 'hex');
  const journal = opening.apply(frame, { target });
  assert.deepEqual(start.plan(journal, { target }), plan);
  const next = Buffer.from(row.extra, 'hex');
  for (const strategy of methods) {
    assert.deepEqual(Watch.replay(journal, goals, { since, target, strategy }).report, report);
    for (const cached of [true, false]) {
      const data = journal.update({ since, cached });
      assert.equal(data.toString('hex'), cached ? row.cached : row.inline);
      const options = { target, cache: cached ? journal.events : null, strategy };
      const checked = start.advance(data, options);
      assert.deepEqual(checked.report, report);
      assert.deepEqual(goals.map(g => checked.watch.receipt(g)), receipts);
      const again = checked.watch.advance(data, options);
      assert.equal(again.watch, checked.watch);
      assert.equal(again.report.events, 0);
      const later = checked.watch.advance(next, {
        target: follow.target,
        strategy: strategy === 'incremental' ? 'batch' : 'incremental',
      });
      assert.deepEqual(later.report, follow);
      assert.deepEqual(goals.map(g => later.watch.receipt(g)), closing);
      assert.equal(checked.watch.pin, target);
    }
  }
  assert.equal(start.pin, since);
  return { start, frame, row };
}

function sweep({ start, frame, row }) {
  const { report, goals, receipts, plan } = row;
  const samples = { incremental: [], batch: [], auto: [] };
  const target = report.target;
  for (let i = 0; i < 36; i++) {
    for (let j = 0; j < methods.length; j++) {
      const strategy = methods[(i + j) % methods.length];
      const begin = process.hrtime.bigint();
      const checked = start.advance(frame, { target, strategy });
      const results = goals.map(g => checked.watch.receipt(g));
      const elapsed = Number(process.hrtime.bigint() - begin);
      assert.deepEqual(checked.report, report);
      assert.deepEqual(results, receipts);
      if (i >= 9) samples[strategy].push(elapsed);
    }
  }
  const medians = methods.map(k => [k, samples[k].toSorted((a, b) => a - b)[13]]);
  return { selected: plan.strategy, samples_ns: samples, median_ns: Object.fromEntries(medians) };
}

const prepared = rows.map(setup);
if (process.argv[2] === '--timing') {
  const cases = Object.fromEntries(prepared.map(item => [item.row.name, sweep(item)]));
  console.log(JSON.stringify({ runtime: process.version, rounds: 27, warmups: 9, cases }));
} else {
  console.log(JSON.stringify(prepared.map(item => item.row.name)));
}
