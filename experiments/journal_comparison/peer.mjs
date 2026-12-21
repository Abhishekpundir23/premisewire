import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { compareJournals, verifyComparison } from '../../integrations/node/journal-comparison.mjs';

function run(row) {
  const { policy, goal, left_target, right_target } = row;
  function load({receiver, update}, target) {
    return new Journal({policy, receiver}).apply(Buffer.from(update, 'hex'), { target });
  }
  const pair = [load(row.left, left_target), load(row.right, right_target), goal];
  const pins = { left_target, right_target };
  const report = compareJournals(...pair, pins);
  const data = Buffer.from(row.packet);
  assert.deepEqual(verifyComparison(data, ...pair, pins), report);
  for (const k of Object.keys(pins)) {
    assert.throws(() => verifyComparison(data, ...pair, {...pins, [k]: '0'.repeat(64)}));
  }
  for (const packet of row.invalid) {
    assert.throws(() => verifyComparison(Buffer.from(packet), ...pair, pins));
  }
  return { packet: Buffer.from(encode(report)).toString(), refused: row.invalid.length + 2 };
}

process.stdout.write(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(run)));
