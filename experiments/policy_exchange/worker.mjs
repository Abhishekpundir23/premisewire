/** Independent Node endpoint for synthetic jobs. No fixture labels cross this boundary. */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from '../../integrations/node/challenge.mjs';
import { offerInterval, verifyInterval } from '../../integrations/node/interval-policy.mjs';

const line = value => Buffer.from(encodeChallenge(value) + '\n');

// The application owns trusted rows, in order, with a verified passing opening.
// This baseline needs no interpreter. It deliberately reads no verdict fields.
function lookup({ feed, host, version }) {
  const samples = feed.samples.slice(host.opening.revision - 1);
  const receipt = sample => encodeChallenge([sample.attempt,
    Object.entries(sample.jobs).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)
      .filter(([, j]) => ['failure','timed_out','success'].includes(j.conclusion))
      .map(([name, j]) => [name, j.id, j.conclusion])]);
  let interrupted = false, gap = false, previous = samples[0].attempt;
  for (const sample of samples) {
    if (!sample) { gap = true; continue; }
    if (sample.attempt > previous + 1) gap = true;
    previous = sample.attempt;
    for (const job of Object.values(sample.jobs)) {
      if (['failure','timed_out'].includes(job.conclusion)) interrupted = true;
      else if (job.conclusion !== 'success') gap = true;
    }
  }
  const last = samples.at(-1);
  if (version === 'v2') {
    if (!last) gap = true;
    else if (receipt(last) !== receipt(samples[0])) interrupted = true;
  } else if (version !== 'v1') throw new Error('unknown version');
  return interrupted ? 'supported' : gap ? 'unknown' : 'refuted';
}

function literal(desk) {
  const h = desk.host;
  return line({ case: h.caseId, digest: h.expected, offset: h.opening.revision,
    policy: h.policyDigest, goal: h.goal, status: lookup(desk) });
}

function request(host) {
  return line({ case: host.caseId, opening: typeof host.opening === 'string' ? host.opening : host.opening.digest, goal: host.goal });
}

function handle({ desk, kind, message }) {
  const { host } = desk;
  const sending = message === undefined;
  if (host.grant !== 'both') return sending ? null : 'denied';
  if (sending) {
    if (kind === 'direct') return request(host);
    if (kind === 'literal') return literal(desk);
    if (kind === 'digest') return createHash('sha256').update(literal(desk)).digest();
    return offerInterval(desk.feed, desk.policy, host, kind);
  }
  const bytes = message;
  if (kind === 'direct') {
    if (!bytes.equals(request(host))) throw new Error('misrouted lookup');
    return lookup(desk);
  }
  if (kind === 'literal' || kind === 'digest') {
    const local = literal(desk);
    const expected = kind === 'literal' ? local : createHash('sha256').update(local).digest();
    return expected.equals(bytes) ? JSON.parse(local).status : 'stale';
  }
  try {
    return verifyInterval(bytes, desk.feed, desk.policy, host, kind).status;
  } catch (error) {
    if (error.message === 'interval delivery differs') return 'stale';
    throw error;
  }
}

const batch = JSON.parse(readFileSync(0,'utf8'));
const measure = process.argv[2] === '--timing';
const rows = batch.map(job => {
  if (job.message !== undefined) job.message = Buffer.from(job.message, 'base64');
  if (job.desk.policy !== undefined) job.desk.policy = Buffer.from(job.desk.policy);
  const start = measure && process.hrtime.bigint();
  const result = handle(job);
  const elapsed = measure && Number(process.hrtime.bigint() - start);
  const value = Buffer.isBuffer(result) ? result.toString('base64') : result;
  return measure ? [value, elapsed] : value;
});
process.stdout.write(JSON.stringify(rows));
