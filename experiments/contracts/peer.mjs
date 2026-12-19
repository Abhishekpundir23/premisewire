/** Node receives only approved Wire policies, trust records, feeds and Python stamps. */
import { readFileSync } from 'node:fs';
import { offerContract, verifyContract } from '../../integrations/node/interval-policy.mjs';

const { offers, policies } = JSON.parse(readFileSync(0, 'utf8'));
const load = pin => Buffer.from(policies[pin]);

function exchange({ before, after, sent, live, stamp: incoming }) {
  const stamp = offerContract(() => sent, () => before, load).toString('hex');
  try {
    const result = verifyContract(Buffer.from(incoming, 'hex'), () => live, () => after, load);
    return { stamp, result };
  } catch (error) {
    if (error.message !== 'contract delivery differs') throw error;
    return { stamp, result: { action: 'reject' } };
  }
}

process.stdout.write(JSON.stringify(offers.map(exchange)));
