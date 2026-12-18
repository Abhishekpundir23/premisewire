/** Read-only answers about checks since a trusted passing review checkpoint. */
import { encodeChallenge } from './challenge.mjs';
import { checkedReviewHistory } from './observer.mjs';

const current = { supported: 'yes', refuted: 'no', unknown: 'unknown' };
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);

function continuous(samples, offset) {
  let attempt = samples[offset - 1].attempt;
  let answer = 'yes';
  for (const sample of samples.slice(offset)) {
    if (sample === null) {
      answer = 'unknown';
      continue;
    }
    // A known failure takes priority over missing observations, in either order.
    if (sample.status === 'refuted') return 'no';
    if (sample.status === 'unknown' || sample.attempt > attempt + 1) answer = 'unknown';
    attempt = sample.attempt;
  }
  return answer;
}

/** The host supplies both trusted heads and the grant independently of the delivery. */
export function reviewInterval(feed, host) {
  const grant = host?.grant;
  if (!['both', 'status', 'receipt', 'none'].includes(grant)) throw new Error('Invalid grant');
  if (grant !== 'both') return { action: 'deny' };

  const { caseId, expected, opening } = host;
  if (typeof caseId !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(caseId) || !pin(expected)) {
    throw new Error('Invalid review case or digest');
  }
  if (!opening || typeof opening !== 'object' || Array.isArray(opening) ||
      Reflect.ownKeys(opening).length !== 4 ||
      !['case', 'revision', 'fingerprint', 'digest'].every(key => Object.hasOwn(opening, key))) {
    throw new Error('Expected an observer head');
  }
  const { case: subject, revision: offset, fingerprint, digest } = opening;
  if (subject !== caseId || !Number.isSafeInteger(offset) || offset < 1 ||
      !pin(fingerprint) || !pin(digest)) throw new Error('Invalid opening');
  const head = { case: subject, revision: offset, fingerprint, digest };
  const samples = checkedReviewHistory(feed, { caseId, expected, openings: [{ opening: head }] });
  const first = samples[offset - 1], latest = samples.at(-1);
  if (first?.status !== 'supported') throw new Error('Expected a passing opening capture');

  let citation = 'unknown';
  if (latest !== null) {
    citation = encodeChallenge(first.receipt) === encodeChallenge(latest.receipt) ? 'yes' : 'no';
  }
  return { action: 'checked', case: caseId, digest: expected, offset, revision: samples.length,
    current: latest === null ? 'unknown' : current[latest.status],
    continuous: continuous(samples, offset), citation };
}
