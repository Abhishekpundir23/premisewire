/** Issue ordinary table stamps. The sender receives no notes, tickets or expected answers. */
import { readFileSync } from 'node:fs';
import { offerTable } from '../../integrations/node/interval-policy.mjs';

const { files, offers } = JSON.parse(readFileSync(0, 'utf8'));
const load = pin => Buffer.from(files[pin], 'ascii');
const stamps = offers.map(({ approval, feed }) =>
  offerTable(() => approval, () => feed, load).toString('hex'));

process.stdout.write(JSON.stringify(stamps));
