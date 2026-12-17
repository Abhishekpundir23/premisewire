/** Offline host guidance for existing reviews. Never returns a release answer. */
import { encodeChallenge } from './challenge.mjs';
import { checkedReviewHistory } from './observer.mjs';

const fields = new Set(['status', 'receipt', 'both']);
const noteKeys = ['opening', 'baseline', 'select', 'grant', 'confirmed'];
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);

function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function decision(action, reason, changed = []) {
  return { action, reason, changed };
}

// Copy the host's selection and checkpoint before touching the caller's feed.
// A withheld note never contributes a checkpoint or baseline to the comparison.
function prepare(caseId, { opening, baseline, select, grant, confirmed }) {
  if (!pin(baseline) || !fields.has(select) || (grant !== 'none' && !fields.has(grant)) ||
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
  if (grant !== 'both' && grant !== select) return { held: decision('deny', 'denied') };
  if (confirmed === null) return { held: decision('ask', 'unconfirmed') };
  if (confirmed !== select) return { held: decision('ask', 'mismatch') };
  return { opening: { case: caseId, revision, fingerprint, digest }, baseline, select };
}

function assess(feed, caseId, expected, notes) {
  if (!name(caseId) || !pin(expected)) throw new Error('Invalid review target');
  const openings = notes.filter(note => !note.held);
  if (!openings.length) return notes.map(note => note.held);
  const samples = checkedReviewHistory(feed, { caseId, expected, openings });
  const firstSeen = new Map(), receipts = new Map();
  samples.forEach((row, index) => {
    if (row && !firstSeen.has(row.fingerprint)) firstSeen.set(row.fingerprint, index);
  });
  function receipt(row) {
    if (!receipts.has(row)) receipts.set(row, encodeChallenge(row.receipt));
    return receipts.get(row);
  }
  return notes.map(({ id, held, opening, baseline, select }) => {
    if (held) return held;
    const { revision } = opening;
    const start = firstSeen.get(baseline);
    if (start === undefined || start >= revision) {
      throw new Error(id ? `Missing baseline for review note ${id}` : 'Original baseline missing from opening history');
    }
    if (samples.at(-1) === null) return decision('wait', 'unavailable');
    const later = samples.slice(revision);
    if (later.includes(null)) return decision('ask', 'interrupted');

    const original = samples[revision - 1];
    const changed = [];
    if (select !== 'status') {
      // Cache receipt encodings only. Currency depends on this particular note's baseline.
      const reference = receipt(samples[start]);
      const current = row => receipt(row) === reference;
      const wasCurrent = current(original);
      if (later.some(row => current(row) !== wasCurrent)) changed.push('receipt_current');
    }
    if (select !== 'receipt' && later.some(row => row.status !== original.status)) {
      changed.push('status');
    }
    return changed.length ? decision('ask', 'changed', changed) : decision('retain', 'unchanged');
  });
}

/** Compare selected facts throughout the window, even if a later rerun restores the verdict. */
export function assessReview(feed, options) {
  if (!exact(options, ['caseId', 'expected', ...noteKeys])) {
    throw new Error('Expected explicit review options');
  }
  const { caseId, expected } = options;
  return assess(feed, caseId, expected, [prepare(caseId, options)])[0];
}

/** Assess a host-owned queue against one verified snapshot, in input order or fail as a unit. */
export function assessReviews(feed, options) {
  if (!exact(options, ['caseId', 'expected', 'notes'])) throw new Error('Expected review queue');
  const { caseId, expected, notes } = options;
  const size = Array.isArray(notes) ? notes.length : 0;
  if (size < 1 || size > 256 || Reflect.ownKeys(notes).length !== size + 1) {
    throw new Error('Expected an array of 1 to 256 notes');
  }
  const ids = new Set(), queue = [];
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(notes, i)) throw new Error(`Missing note at position ${i + 1}`);
    const note = notes[i];
    if (!exact(note, ['id', ...noteKeys])) throw new Error(`Invalid note at position ${i + 1}`);
    const { id } = note;
    if (!name(id)) throw new Error(`Invalid note ID at position ${i + 1}`);
    if (ids.has(id)) throw new Error(`Duplicate review note ID ${id}`);
    ids.add(id);
    try {
      queue.push({ id, ...prepare(caseId, note) });
    } catch (error) {
      throw new Error(`Review note ${id}: ${error.message}`);
    }
  }
  const results = assess(feed, caseId, expected, queue);
  return results.map((result, i) => ({ id: queue[i].id, ...result }));
}
