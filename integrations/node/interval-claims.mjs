/** Bind an executable PremiseWire statement to a checked history and opening. */
import { createHash } from 'node:crypto';
import { reviewInterval } from './review-interval.mjs';

const rules = [
  'source observer interval.checked checks.pass checks.steady citation.matches',
  'rule same report.unchanged <- checks.pass & checks.steady & citation.matches',
  'rule failed !report.unchanged <- !checks.pass',
  'rule interrupted !report.unchanged <- !checks.steady',
  'rule replaced !report.unchanged <- !citation.matches',
  'rule restored checks.recovered <- checks.pass & !checks.steady',
  'rule steady !checks.recovered <- checks.steady',
  'rule failing !checks.recovered <- !checks.pass',
];
const fields = [['current', 'checks.pass'], ['continuous', 'checks.steady'],
  ['citation', 'citation.matches']];

export function intervalWire(feed, host) {
  const row = reviewInterval(feed, host);
  if (row.action === 'deny') return null;
  const evidence = `${row.case} ${row.offset}..${row.revision} sha256 ${row.digest}`;
  const id = createHash('sha256').update(evidence).digest('hex').slice(0, 55);
  const claims = ['interval.checked'];
  for (const [key, atom] of fields) {
    if (row[key] !== 'unknown') claims.push(row[key] === 'yes' ? atom : '!' + atom);
  }
  const events = claims.map((claim, i) =>
    `observer:${i + 1} + ${claim} ${JSON.stringify(evidence)}`);
  return [`wire 1 interval.${id}`, ...rules, ...events].join('\n') + '\n';
}

export function verifyIntervalWire(proposed, feed, host) {
  const local = intervalWire(feed, host);
  if (local === null) return null;
  if (!(proposed instanceof Uint8Array) || !Buffer.from(local).equals(proposed)) {
    throw new Error('Statement does not match the authorized interval');
  }
  return local;
}
