/** Recover proof of a local arrival separately from permission to view its answers. */
import { createHash } from 'node:crypto';
import { realpathSync, statSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { pathToFileURL } from 'node:url';
import { encodeChallenge } from './challenge.mjs';
import { _resumeReviewRefs } from './review-checkpoint.mjs';

const route = ['database', 'caseId', 'reviewer'];
const sources = ['checkpoint', 'feed', 'pending', 'packets'];
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const unavailable = () => new Error('Review unavailable. Ask the host to refresh the review.');

function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

// Check the stored selection even on the receipt-only path, without reading live evidence.
function selection(text) {
  if (typeof text !== 'string' || text.length > 65536) throw unavailable();
  const slots = JSON.parse(text);
  if (!Array.isArray(slots) || slots.length < 1 || slots.length > 512) throw unavailable();
  const notes = new Set(), seen = new Set();
  for (const slot of slots) {
    if (!exact(slot, ['id', 'field']) || !name(slot.id) ||
        !['status', 'receipt_current'].includes(slot.field)) throw unavailable();
    notes.add(slot.id);
    seen.add(slot.id + '/' + slot.field);
  }
  if (notes.size > 256 || seen.size !== slots.length || encodeChallenge(slots) !== text) {
    throw unavailable();
  }
  return slots;
}

function arrival(db, request, caseId, reviewer) {
  // Node 22 truncates SQLite text at a NUL. Reject it before reading the row.
  const row = db.prepare(`
    SELECT slots, digest, expected, binding FROM review_deliveries
    WHERE request=? AND case_id=? AND reviewer=? AND state IN ('accepted','acknowledged')
      AND length(CAST(slots AS BLOB)) <= 65536
      AND instr(slots || digest || expected || binding, char(0)) = 0
      AND EXISTS (SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_deliveries')
  `).get(request, caseId, reviewer);
  if (!row || !pin(row.expected) || !pin(row.digest) || !pin(row.binding)) throw unavailable();
  const slots = selection(row.slots);
  const context = ['premisewire/review-delivery/1', request, caseId, reviewer,
    row.expected, row.digest, slots];
  const id = createHash('sha256').update(encodeChallenge(context)).digest('hex');
  if (id !== row.binding) throw unavailable();
  return { id, slots, expected: row.expected, digest: row.digest };
}

function accepted(request, { database, caseId, reviewer }) {
  if (!name(request) || !name(caseId) || !name(reviewer) ||
      typeof database !== 'string' || ['', '-', ':memory:'].includes(database) ||
      !statSync(database).isFile()) throw unavailable();
  const url = pathToFileURL(realpathSync.native(database)).href;
  const db = new DatabaseSync(url + '?mode=ro', { readOnly: true });
  try {
    db.exec('PRAGMA busy_timeout=5000; BEGIN');
    if (db.prepare('PRAGMA application_id').get().application_id !== 0x50575431 ||
        db.prepare('PRAGMA user_version').get().user_version !== 2) throw unavailable();
    const record = arrival(db, request, caseId, reviewer);
    db.exec('COMMIT');
    return record;
  } finally {
    db.close();
  }
}

/** A past acceptance survives both acknowledgement and loss of current evidence. */
export function deliveryReceipt(request, host) {
  try {
    if (!exact(host, route)) throw unavailable();
    const { id } = accepted(request, host);
    return { format: 'premisewire/review-arrival/1', request, id };
  } catch {
    throw unavailable();
  }
}

/** Reopen only an accepted intent and verify its saved selection against the current desk. */
export function readDelivery(request, host) {
  try {
    if (!exact(host, [...route, ...sources])) throw unavailable();
    const { database, caseId, reviewer, checkpoint, feed, pending, packets } = host;
    const target = { database, caseId, reviewer };
    const { id, slots, expected, digest } = accepted(request, target);
    // Arrival and all live tickets must agree inside the same final read transaction.
    return _resumeReviewRefs(checkpoint, digest, slots,
      { ...target, expected, feed, pending, packets }, db => {
        if (arrival(db, request, caseId, reviewer).id !== id) throw unavailable();
      });
  } catch {
    // Avoid revealing paths, private routing or whether a request exists on this desk.
    throw unavailable();
  }
}
