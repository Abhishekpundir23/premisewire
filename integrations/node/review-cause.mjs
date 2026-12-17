/** Explain the first relevant event in the interval since a reviewer's last display. */
import { createHash } from 'node:crypto';
import { encodeChallenge } from './challenge.mjs';
import { checkedReviewWindow, checkedReviewWindows } from './recheck.mjs';

const FORMAT = 'premisewire/review-cause/1';

function firstEvent({ note, samples, held }, receipt = row => encodeChallenge(row.receipt)) {
  const { seen, grant, confirmed, select, baseline, opening } = note;
  if (seen && (grant !== seen.grant || confirmed !== seen.confirmed)) return { kind: 'access' };
  if (held) return { kind: 'withheld' };

  // Never rebase the original receipt on an intervening display.
  const reference = select === 'status' ? null :
    receipt(samples.find(row => row?.fingerprint === baseline));
  function project(row) {
    if (row === null) return null;
    const fields = {};
    if (select !== 'status') fields.receipt_current = receipt(row) === reference;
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

function projectCause(window, receipt) {
  const { caseId, expected, reviewer, note, attention } = window;
  const binding = encodeChallenge([FORMAT, caseId, expected, reviewer, note]);
  const context = createHash('sha256').update(binding).digest('hex');
  const cause = attention === 'new' ? firstEvent(window, receipt) : null;
  return { format: FORMAT, context, attention, cause };
}

/** Inputs come from the host. Only this projection may be sent to the authorized worker. */
export function explainReview(feed, options) {
  return projectCause(checkedReviewWindow(feed, options));
}

/** Compute ordinary v1 packets in host order, sharing one checked history and receipt cache. */
export function explainReviews(feed, options) {
  const { windows, receipt } = checkedReviewWindows(feed, options);
  return windows.map(window => projectCause(window, receipt));
}

function verify(packet, limit, recompute) {
  if (!(typeof packet === 'string' || packet instanceof Uint8Array) ||
      Buffer.byteLength(packet) > limit) {
    throw new Error(`Expected up to ${limit} bytes of UTF-8 JSON`);
  }
  const bytes = Buffer.from(packet);
  const body = bytes.at(-1) === 10 ? bytes.subarray(0, -1) : bytes;
  const expected = recompute();
  if (!body.equals(Buffer.from(encodeChallenge(expected)))) {
    throw new Error('Review cause differs from the verified display context or evidence');
  }
  return expected;
}

/** Recompute from independent inputs. Equality to canonical bytes rejects alternate encodings. */
export function verifyReviewCause(packet, feed, options) {
  return verify(packet, 1024, () => explainReview(feed, options));
}

/** Require the entire canonical array to agree before releasing any verified row. */
export function verifyReviewCauses(packets, feed, options) {
  return verify(packets, 256 * 1024, () => explainReviews(feed, options));
}
