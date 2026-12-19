/** One process, two approved tables, a fresh approval for every delivery. */
import { readFileSync } from 'node:fs';
import { prepareTable, offerTable, verifyTable } from '../../integrations/node/interval-policy.mjs';

const { files, offers } = JSON.parse(readFileSync(0, 'utf8'));
const cached = new Map();
const raw = pin => Buffer.from(files[pin], 'ascii');

function compare({ feed, approvals, stamps: received }) {
  const results = {}, stamps = {};
  for (const [version, approval] of Object.entries(approvals)) {
    function prepared(pin) {
      if (!cached.has(pin)) cached.set(pin, prepareTable(raw(pin), approval.table));
      return cached.get(pin);
    }
    results[version] = verifyTable(Buffer.from(received[version], 'hex'),
      () => approval, () => feed, prepared);
    stamps[version] = offerTable(() => approval, () => feed, raw).toString('hex');
  }
  try {
    verifyTable(Buffer.from(received.v1, 'hex'), () => approvals.v2, () => feed,
      pin => cached.get(pin));
  } catch (error) {
    if (error.message !== 'table delivery differs') throw error;
    return { results, stamps, stale: 'reject' };
  }
  throw new Error('Previous revision accepted');
}

process.stdout.write(JSON.stringify(offers.map(compare)));
