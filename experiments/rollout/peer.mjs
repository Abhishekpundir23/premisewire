/** Independent recipient for the rollout replay. No expected labels or rule source. */
import { readFileSync } from 'node:fs';
import { checkRollout, verifyRollout } from '../../integrations/node/rollout.mjs';

const { offers, files } = JSON.parse(readFileSync(0, 'utf8'));
const load = pin => Buffer.from(files[pin], 'ascii');

function replay({ host, feed, stamp, report }) {
  const inputs = [() => feed, load, () => Buffer.from(stamp, 'hex')];
  const args = [() => host, ...inputs];
  verifyRollout(report, ...args);
  const reply = checkRollout(...args);
  const updated = { ...host, after: { ...host.after, epoch: host.after.epoch + 1 } };
  let calls = 0;
  const withdrawn = verifyRollout(report, () => ++calls === 6 ? { grant: 'none' } : host,
    ...inputs);
  if (JSON.stringify(withdrawn) !== '{"action":"deny"}') throw new Error('Withdrawal ignored');
  try {
    verifyRollout(report, () => updated, ...inputs);
  } catch (error) {
    if (error.message !== 'rollout delivery differs') throw error;
    return { reply, stale: 'reject', withdrawn: 'deny' };
  }
  throw new Error('Accepted a report issued for the previous permission epoch');
}

process.stdout.write(JSON.stringify(offers.map(replay)));
