/** Resolve references against the receiver's chosen fields and current review desk. */
import { createHash } from 'node:crypto';
import { closeSync, constants, fstatSync, openSync, readSync } from 'node:fs';
import { isDeepStrictEqual } from 'node:util';
import { encodeChallenge } from './challenge.mjs';
import { verifyReviewCauses } from './review-cause.mjs';
import { _pendingReviews, pendingReviews } from './review-desk.mjs';
import { reviewDestination } from './review-direction.mjs';

const keys = ['caseId', 'expected', 'reviewer', 'database', 'feed', 'packets', 'pending'];
const unavailable = () => new Error('Review unavailable. Ask the host to refresh the review.');
const hash = (data, encoding) => createHash('sha256').update(encodeChallenge(data)).digest(encoding);

function exact(value, names) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === names.length && names.every(key => Object.hasOwn(value, key));
}

function selection(slots) {
  const size = Array.isArray(slots) ? slots.length : 0;
  if (size < 1 || size > 512 || Reflect.ownKeys(slots).length !== size + 1) {
    throw new Error('Expected 1 to 512 review fields');
  }
  const selected = [], seen = new Set();
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(slots, i)) throw new Error('Missing review field');
    const slot = slots[i];
    if (!exact(slot, ['id', 'field'])) throw new Error('Expected a note ID and field');
    const { id, field } = slot;
    if (typeof id !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(id) ||
        !['status', 'receipt_current'].includes(field) || seen.has(id + '/' + field)) {
      throw new Error('Invalid or repeated review field');
    }
    seen.add(id + '/' + field);
    selected.push({ id, field });
  }
  return selected;
}

// Cap the actual read, even if a file grows after the size check.
function read(path, limit) {
  if (typeof path !== 'string' || !path || path === '-') throw unavailable();
  const fd = openSync(path, constants.O_RDONLY | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > limit) throw unavailable();
    const bytes = Buffer.alloc(stat.size + 1);
    let used = 0;
    while (used < bytes.length) {
      const count = readSync(fd, bytes, used, bytes.length - used);
      if (!count) break;
      used += count;
    }
    if (used !== stat.size) throw unavailable();
    return bytes.subarray(0, used);
  } finally {
    closeSync(fd);
  }
}

function body(bytes) {
  return bytes.at(-1) === 10 ? bytes.subarray(0, -1) : bytes;
}

function check(slots, host, issue, loadDraft, checkArrival) {
  const selected = selection(slots);
  try {
    if (!exact(host, keys)) throw unavailable();
    const { caseId, expected, reviewer, database, pending: path, packets, feed } = host;
    const wire = body(read(path, 4096 * 256));
    const pending = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(wire));
    if (!wire.equals(Buffer.from(encodeChallenge(pending)))) throw unavailable();

    // Pin the selection, host and ticket list before waiting for checkpoint I/O.
    // Both desk transactions below must use those same tickets after the wait.
    const draft = loadDraft?.();
    const queue = { caseId, expected, reviewer, pending };
    const reviews = pendingReviews(database, queue);
    const verified = verifyReviewCauses(read(packets, 256 * 1024), read(feed, 8 * 1024 * 1024),
      { caseId, expected, reviews });
    const rows = new Map(pending.map(({ id }, index) => {
      const { attention, cause } = verified[index];
      return [id, { id, attention, cause }];
    }));
    const values = selected.map(({ id, field }) => reviewDestination(rows.get(id), field));
    let refs;
    if (issue) {
      const context = hash(['premisewire/review-queue/1', caseId, expected, reviewer,
        pending, verified], 'hex');
      refs = values.map(value => 'r1.' + hash(['premisewire/review-ref/1', context, value], 'base64url'));
    }
    // Use a new transaction after file I/O. A single changed ticket cancels every slot.
    if (!isDeepStrictEqual(reviews, _pendingReviews(database, queue, checkArrival))) {
      throw unavailable();
    }
    return { refs, values, draft, pending, verified };
  } catch {
    // Keep private paths, ticket state and note membership out of errors.
    throw unavailable();
  }
}

/** Private input for an offer. Keep every ticket and field on this host. */
export function _checkedReport(slots, host) {
  const { pending, verified, values } = check(slots, host, false);
  return { pending, verified, values };
}

/** Fill a fixed host template without sending a draft. */
export function reviewValues(slots, host) {
  return check(slots, host, false).values;
}

/** Issue references for the selected fields without disclosing their values. */
export function reviewRefs(slots, host) {
  return check(slots, host, true).refs;
}

/** Compare the complete draft with fresh references. No draft data selects a lookup. */
export function resolveReviewRefs(draft, slots, host) {
  if (!(typeof draft === 'string' || draft instanceof Uint8Array) ||
      Buffer.byteLength(draft) > 32768) throw new Error('Expected up to 32768 draft bytes');
  const wire = body(Buffer.from(draft));
  return _resolveFromReader(() => wire, slots, host);
}

/** Internal adapter for a synchronous reader of compact bytes without a final LF. */
export function _resolveFromReader(loadDraft, slots, host, checkArrival) {
  const { refs, values, draft } = check(slots, host, true, loadDraft, checkArrival);
  if (!Buffer.isBuffer(draft) || !Buffer.from(encodeChallenge(refs)).equals(draft)) {
    throw new Error('Review references differ');
  }
  return values;
}
