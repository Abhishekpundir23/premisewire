// Recompute both the packet and its meaning against the same trusted local context.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from '../../integrations/node/journal.mjs';
import { decisionBrief, verifyBrief } from '../../integrations/node/journal-brief.mjs';

function compare(row) {
  const { policy, receiver, goal, since, target } = row;
  const journal = new Journal({ policy, receiver }).apply(Buffer.from(row.journal, 'hex'), { target });
  const context = { since, target };
  const sent = decisionBrief(journal, goal, context);
  const received = Buffer.from(row.packet);
  assert.deepEqual(sent, received);
  assert.deepEqual(verifyBrief(received, journal, goal, context), JSON.parse(row.packet));
  const invalid = '0'.repeat(64);
  assert.throws(() => verifyBrief(received, journal, goal, { since, target: invalid }));
  assert.throws(() => verifyBrief(received, journal, goal, { since: invalid, target }));
  for (const data of row.invalid) {
    assert.throws(() => verifyBrief(Buffer.from(data), journal, goal, context));
  }
  return { packet: sent.toString(), refused: row.invalid.length + 2 };
}

const rows = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(rows.map(compare)));
