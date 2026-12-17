/** Offline host guidance for existing reviews. Never returns a release answer. */
import { createHash } from 'node:crypto';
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

function gate(select, grant, confirmed) {
  if ((grant !== 'none' && !fields.has(grant)) || (confirmed !== null && !fields.has(confirmed))) {
    throw new Error('Invalid review access');
  }
  if (grant !== 'both' && grant !== select) return decision('deny', 'denied');
  if (confirmed === null) return decision('ask', 'unconfirmed');
  if (confirmed !== select) return decision('ask', 'mismatch');
  return null;
}

// Copy the host's selection and checkpoint before touching the caller's feed.
// A withheld note never contributes a checkpoint or baseline to the comparison.
function prepare(caseId, { opening, baseline, select, grant, confirmed }) {
  if (!pin(baseline) || !fields.has(select)) throw new Error('Invalid review options');
  if (!exact(opening, ['case', 'revision', 'fingerprint', 'digest'])) {
    throw new Error('Expected an observer head');
  }
  const { case: subject, revision, fingerprint, digest } = opening;
  if (subject !== caseId || !Number.isSafeInteger(revision) || revision < 1 || revision > 256 ||
      !pin(fingerprint) || !pin(digest)) {
    throw new Error('Expected an available opening revision for this case');
  }
  return { opening: { case: caseId, revision, fingerprint, digest }, baseline, select,
    grant, confirmed, held: gate(select, grant, confirmed) };
}

// The tag binds the checkpoint to the note's lifetime. The host remains responsible
// for saving a checkpoint only when the corresponding row was actually displayed.
function displayTag({ id, instance, opening, baseline, select }, grant, confirmed, revision, digest) {
  const data = ['premisewire/review-display/1', id, instance, opening, baseline, select,
    grant, confirmed, revision, digest];
  return createHash('sha256').update(encodeChallenge(data)).digest('hex');
}

function previousDisplay(note, seen) {
  if (!name(note.instance)) throw new Error('Invalid review instance');
  if (seen === null) return null;
  if (!exact(seen, ['grant', 'confirmed', 'revision', 'digest', 'tag'])) {
    throw new Error('Expected a display checkpoint');
  }
  const { grant, confirmed, revision, digest, tag } = seen;
  const held = gate(note.select, grant, confirmed);
  const valid = held ? revision === null && digest === null :
    Number.isSafeInteger(revision) && revision >= note.opening.revision && revision <= 256 && pin(digest);
  if (!valid || tag !== displayTag(note, grant, confirmed, revision, digest)) {
    throw new Error('Invalid display checkpoint for this note');
  }
  return { grant, confirmed, revision, digest, tag };
}

function assess(feed, caseId, expected, notes, updates = false) {
  if (!name(caseId) || !pin(expected)) throw new Error('Invalid review target');
  const openings = notes.filter(note => !note.held);
  const samples = openings.length ? checkedReviewHistory(feed, { caseId, expected, openings }) : [];
  const firstSeen = new Map(), receipts = new Map();
  samples.forEach((row, index) => {
    if (row && !firstSeen.has(row.fingerprint)) firstSeen.set(row.fingerprint, index);
  });
  function receipt(row) {
    if (!receipts.has(row)) receipts.set(row, encodeChallenge(row.receipt));
    return receipts.get(row);
  }
  function compare({ id, baseline, select, opening }, revision) {
    const start = firstSeen.get(baseline);
    if (start === undefined || start >= opening.revision) {
      throw new Error(id ? `Missing baseline for review note ${id}` : 'Original baseline missing from opening history');
    }
    if (samples.at(-1) === null) return decision('wait', 'unavailable');
    const later = samples.slice(revision);
    const original = samples[revision - 1];
    if (original === null || later.includes(null)) return decision('ask', 'interrupted');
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
  }
  const results = notes.map(note => {
    const { held, opening, grant, confirmed, seen } = note;
    const result = held ?? compare(note, opening.revision);
    if (!updates) return result;

    const revision = held ? null : samples.length;
    const digest = held ? null : expected;
    const tag = displayTag(note, grant, confirmed, revision, digest);
    const checkpoint = { grant, confirmed, revision, digest, tag };
    let attention = 'open';
    if (result.action === 'retain') {
      attention = 'clear';
    } else if (!seen || grant !== seen.grant || confirmed !== seen.confirmed) {
      attention = 'new';
    } else if (!held && seen.revision < revision && compare(note, seen.revision).action !== 'retain') {
      // Reuse the same field comparison over only the unseen interval. A gap
      // at either end counts, as does a value that changed and then returned.
      attention = 'new';
    }
    return { ...result, attention, checkpoint };
  });
  return { results, samples, receipt };
}

/** Compare selected facts throughout the window, even if a later rerun restores the verdict. */
export function assessReview(feed, options) {
  if (!exact(options, ['caseId', 'expected', ...noteKeys])) {
    throw new Error('Expected explicit review options');
  }
  const { caseId, expected } = options;
  return assess(feed, caseId, expected, [prepare(caseId, options)]).results[0];
}

function reviewQueue(feed, options, updates) {
  if (!exact(options, ['caseId', 'expected', 'notes'])) throw new Error('Expected review queue');
  const { caseId, expected, notes } = options;
  const size = Array.isArray(notes) ? notes.length : 0;
  if (size < 1 || size > 256 || Reflect.ownKeys(notes).length !== size + 1) {
    throw new Error('Expected an array of 1 to 256 notes');
  }
  const keys = updates ? ['id', ...noteKeys, 'instance', 'seen'] : ['id', ...noteKeys];
  const ids = new Set(), queue = [];
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(notes, i)) throw new Error(`Missing note at position ${i + 1}`);
    const note = notes[i];
    if (!exact(note, keys)) throw new Error(`Invalid note at position ${i + 1}`);
    const { id } = note;
    if (!name(id)) throw new Error(`Invalid note ID at position ${i + 1}`);
    if (ids.has(id)) throw new Error(`Duplicate review note ID ${id}`);
    ids.add(id);
    try {
      const request = { id, ...prepare(caseId, note) };
      if (updates) {
        request.instance = note.instance;
        request.seen = previousDisplay(request, note.seen);
      }
      queue.push(request);
    } catch (error) {
      throw new Error(`Review note ${id}: ${error.message}`);
    }
  }
  const { results } = assess(feed, caseId, expected, queue, updates);
  return results.map((result, i) => ({ id: queue[i].id, ...result }));
}

/** Assess a host-owned queue against one verified snapshot, in input order or fail as a unit. */
export function assessReviews(feed, options) {
  return reviewQueue(feed, options, false);
}

/** Keep each decision and flag new attention since that note's last trusted display. */
export function reviewUpdates(feed, options) {
  return reviewQueue(feed, options, true);
}

function causeRequest(caseId, reviewer, note) {
  if (!name(reviewer) || !exact(note, ['id', ...noteKeys, 'instance', 'seen', 'version'])) {
    throw new Error('Expected a reviewer and one versioned note');
  }
  const { id, instance, version } = note;
  if (!name(id) || !Number.isSafeInteger(version) || version < 1) {
    throw new Error('Invalid note ID or version');
  }
  const request = { id, instance, version, ...prepare(caseId, note) };
  request.seen = previousDisplay(request, note.seen);
  return request;
}

/** Private host state for computing causes. Return only projections to authorized readers. */
export function checkedReviewWindows(feed, options) {
  if (!exact(options, ['caseId', 'expected', 'reviews'])) {
    throw new Error('Expected explicit cause queue options');
  }
  const { caseId, expected, reviews } = options;
  const size = Array.isArray(reviews) ? reviews.length : 0;
  if (size < 1 || size > 256 || Reflect.ownKeys(reviews).length !== size + 1) {
    throw new Error('Expected an array of 1 to 256 reviews');
  }
  const keys = new Set(), queue = [], reviewers = [];
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(reviews, i)) throw new Error('Missing review');
    const item = reviews[i];
    if (!exact(item, ['reviewer', 'note'])) throw new Error('Invalid review entry');
    const { reviewer, note } = item;
    const request = causeRequest(caseId, reviewer, note);
    // Neither name can contain a slash. A new instance still occupies the same slot.
    const key = reviewer + '/' + request.id;
    if (keys.has(key)) throw new Error('Duplicate reviewer and note ID');
    keys.add(key);
    queue.push(request);
    reviewers.push(reviewer);
  }
  const { results, samples, receipt } = assess(feed, caseId, expected, queue, true);
  const windows = queue.map(({ held, ...note }, i) => ({
    caseId, expected, reviewer: reviewers[i], note, samples: held ? [] : samples,
    held, attention: results[i].attention
  }));
  return { windows, receipt };
}

/** Internal host snapshot for the cause reader. Never send this private evidence to an agent. */
export function checkedReviewWindow(feed, options) {
  if (!exact(options, ['caseId', 'expected', 'reviewer', 'note'])) {
    throw new Error('Expected explicit cause options');
  }
  const { caseId, expected, reviewer, note } = options;
  return checkedReviewWindows(feed, { caseId, expected, reviews: [{ reviewer, note }] }).windows[0];
}
