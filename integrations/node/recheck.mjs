/** Offline host guidance for an existing review. Never returns a release answer. */
import { encodeChallenge } from './challenge.mjs';
import { buildFeedDelta } from './observer.mjs';

const fields = new Set(['status', 'receipt', 'both']);
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);

function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function decision(action, reason, changed = []) {
  return { action, reason, changed };
}

/** Compare selected facts throughout the window, even if a later rerun restores the verdict. */
export function assessReview(feed, options) {
  if (!exact(options, ['caseId', 'expected', 'opening', 'baseline', 'select', 'grant', 'confirmed'])) {
    throw new Error('Expected explicit review options');
  }
  const { caseId, expected, opening, baseline, select, grant, confirmed } = options;
  if (typeof caseId !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(caseId) || !pin(expected) || !pin(baseline) ||
      !fields.has(select) || (grant !== 'none' && !fields.has(grant)) ||
      (confirmed !== null && !fields.has(confirmed))) {
    throw new Error('Invalid review options');
  }
  if (!exact(opening, ['case', 'revision', 'fingerprint', 'digest'])) {
    throw new Error('Expected an observer head');
  }
  const { case: subject, revision, fingerprint, digest } = opening;
  if (subject !== caseId || !Number.isSafeInteger(revision) || revision < 1 || revision > 256 ||
      !pin(fingerprint) || !pin(digest)) {
    throw new Error('Expected an available opening revision for this case');
  }
  if (grant !== 'both' && grant !== select) return decision('deny', 'denied');
  if (confirmed === null) return decision('ask', 'unconfirmed');
  if (confirmed !== select) return decision('ask', 'mismatch');

  // Parse the same immutable text used for validation. The observer checks every
  // capture, the full ordering and all four fields of the opening checkpoint.
  if (feed instanceof Uint8Array) {
    if (feed.byteLength > 8 * 1024 * 1024) throw new Error('Run feed exceeds 8 MiB');
    feed = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(feed);
  }
  const text = typeof feed === 'string' ? feed : encodeChallenge(feed);
  const since = { case: caseId, revision, fingerprint, digest };
  const delta = buildFeedDelta(text, { since });
  if (delta.digest !== expected) throw new Error('Wrong target history digest');
  const { samples } = JSON.parse(text);
  const source = samples.slice(0, revision).find(row => row?.fingerprint === baseline);
  if (!source) throw new Error('Original baseline missing from opening history');
  const later = delta.samples;
  if (later.at(-1) === null) return decision('wait', 'unavailable');
  if (later.includes(null)) return decision('ask', 'interrupted');

  const original = samples[revision - 1];
  const changed = [];
  if (select !== 'status') {
    // Two later receipts can differ while the selected one remains out of date.
    const receipt = encodeChallenge(source.receipt);
    const current = row => encodeChallenge(row.receipt) === receipt;
    const wasCurrent = current(original);
    if (later.some(row => current(row) !== wasCurrent)) changed.push('receipt_current');
  }
  if (select !== 'receipt' && later.some(row => row.status !== original.status)) {
    changed.push('status');
  }
  return changed.length ? decision('ask', 'changed', changed) : decision('retain', 'unchanged');
}
