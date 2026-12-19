/** Execute synthetic sender and receiver in a separate runtime without answer labels. */
import { readFileSync } from 'node:fs';
import { offerQueue, verifyQueue } from '../../integrations/node/interval-policy.mjs';

function receive({ host, feed, files, switch: at, changed, stamp, edit }) {
  const reads = { authority: 0, feed: 0, policy: 0 };
  const authority = () => {
    reads.authority++;
    return at && reads.authority >= at ? changed : host;
  };
  const loadFeed = () => { reads.feed++; return feed; };
  const loadPolicy = key => { reads.policy++; return Buffer.from(files[key]); };
  const incoming = Buffer.from(stamp, 'hex');
  if (edit) incoming[0] ^= 1;
  try {
    const decision = verifyQueue(incoming, authority, loadFeed, loadPolicy);
    if (decision.action === 'deny' && Object.keys(decision).length === 1) {
      return { outcome: 'deny', decision: null, reads };
    }
    return { outcome: decision.action, decision, reads };
  } catch (error) {
    if (error.message !== 'queue delivery differs') throw error;
    return { outcome: 'reject', decision: null, reads };
  }
}

function run(data) {
  const stamp = offerQueue(() => data.sender, () => data.original,
    key => Buffer.from(data.files[key]));
  return { stamp: stamp.toString('hex'), receipt: receive(data) };
}

process.stdout.write(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(run)));
