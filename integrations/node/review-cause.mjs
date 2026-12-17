/** Explain the first relevant event in the interval since a reviewer's last display. */
import { createHash } from 'node:crypto';
import { encodeChallenge } from './challenge.mjs';
import { checkedReviewWindow } from './recheck.mjs';

const FORMAT = 'premisewire/review-cause/1';

function firstEvent({ note, samples, held }) {
  const { seen, grant, confirmed, select, baseline, opening } = note;
  if (seen && (grant !== seen.grant || confirmed !== seen.confirmed)) return { kind: 'access' };
  if (held) return { kind: 'withheld' };

  // Never rebase the original receipt on an intervening display.
  const reference = select === 'status' ? null :
    encodeChallenge(samples.find(row => row?.fingerprint === baseline).receipt);
  function project(row) {
    if (row === null) return null;
    const fields = {};
    if (select !== 'status') fields.receipt_current = encodeChallenge(row.receipt) === reference;
    if (select !== 'receipt') fields.status = row.status;
    return fields;
  }

  const start = seen?.revision ?? opening.revision;
  let before = project(samples[start - 1]);
  for (let index = start; index < samples.length; index++) {
    const revision = index + 1;
    if (samples[index] === null) return { kind: 'lost', revision };
    if (before === null) return { kind: 'restored', revision };
    const after = project(samples[index]);
    const fields = {};
    for (const key of Object.keys(before)) {
      if (before[key] !== after[key]) fields[key] = [before[key], after[key]];
    }
    if (Object.keys(fields).length) return { kind: 'change', revision, fields };
    before = after;
  }
  throw new Error('New attention without a qualifying event');
}

/** Inputs come from the host. Only this projection may be sent to the authorized worker. */
export function explainReview(feed, options) {
  const window = checkedReviewWindow(feed, options);
  const { caseId, expected, reviewer, note, attention } = window;
  const binding = encodeChallenge([FORMAT, caseId, expected, reviewer, note]);
  const context = createHash('sha256').update(binding).digest('hex');
  const cause = attention === 'new' ? firstEvent(window) : null;
  return { format: FORMAT, context, attention, cause };
}

/** Recompute from independent inputs. Equality to canonical bytes rejects alternate encodings. */
export function verifyReviewCause(packet, feed, options) {
  if (!(typeof packet === 'string' || packet instanceof Uint8Array) ||
      Buffer.byteLength(packet) > 1024) {
    throw new Error('Expected up to 1024 bytes of UTF-8 JSON');
  }
  const bytes = Buffer.from(packet);
  const body = bytes.at(-1) === 10 ? bytes.subarray(0, -1) : bytes;
  const expected = explainReview(feed, options);
  if (!body.equals(Buffer.from(encodeChallenge(expected)))) {
    throw new Error('Review cause differs from the verified display context or evidence');
  }
  return expected;
}
