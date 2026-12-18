/** Read pending reviews or confirm the rows the trusted host actually displayed. */
import { createHash } from 'node:crypto';
import { realpathSync, statSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { pathToFileURL } from 'node:url';
import { encodeChallenge } from './challenge.mjs';

const application = 0x50575431;
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const hash = data => createHash('sha256').update(encodeChallenge(data)).digest('hex');
const fields = new Set(['status', 'receipt', 'both']);

function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

// Copy the host's selection before opening the database.
function request(host, pending = false) {
  const keys = pending ? ['caseId', 'reviewer', 'expected', 'pending'] : ['caseId', 'reviewer', 'shown'];
  if (!exact(host, keys)) throw new Error('Expected a review desk request');
  const { caseId, reviewer } = host;
  const rows = pending ? host.pending : host.shown;
  const size = Array.isArray(rows) ? rows.length : 0;
  if (!name(caseId) || !name(reviewer) || size < 1 || size > 256 ||
      Reflect.ownKeys(rows).length !== size + 1) {
    throw new Error('Expected a case, reviewer and 1 to 256 review rows');
  }
  const fields = pending ? ['reviewer', 'id', 'ticket'] : ['id', 'ticket'];
  const tickets = new Map();
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(rows, i)) throw new Error('Missing review row');
    const row = rows[i];
    if (!exact(row, fields) || (pending && row.reviewer !== reviewer)) {
      throw new Error('Expected a review ID and ticket for one reviewer');
    }
    const { id, ticket } = row;
    if (!name(id) || !pin(ticket) || tickets.has(id)) throw new Error('Invalid or repeated display row');
    tickets.set(id, ticket);
  }
  return { caseId, reviewer, tickets };
}

export function _checkStore(db) {
  if (db.prepare('PRAGMA application_id').get().application_id !== application ||
      db.prepare('PRAGMA user_version').get().user_version !== 2) {
    throw new Error('Expected a PremiseWire turn store v2');
  }
}

function publication(db, caseId) {
  _checkStore(db);
  const head = db.prepare(`
    SELECT revision, fingerprint, digest, pins FROM heads JOIN observer_streams USING(case_id)
    WHERE case_id=? AND typeof(revision)='integer'
      AND instr(pins || digest || coalesce(fingerprint, ''), char(0)) = 0
  `).get(caseId);
  if (!head) throw new Error('Missing observed history');
  const pins = JSON.parse(head.pins);
  if (!Array.isArray(pins) || pins.length < 1 || pins.length > 256 ||
      pins.length !== head.revision || pins.at(-1) !== head.fingerprint || !pin(pins[0]) ||
      pins.some((p, i) => (p !== null && !pin(p)) || p === pins[i - 1]) ||
      encodeChallenge(pins) !== head.pins || hash(['premisewire/run-feed/1', caseId, pins]) !== head.digest) {
    throw new Error('Inconsistent observed history');
  }
  return { ...head, pins };
}

// Node 22 can truncate SQLite text at a NUL. Reject it in SQLite for both
// display operations and the publication above. The first display has no seen row.
const displayQuery = `
  SELECT note, pending, seen, confirmed FROM review_displays
  WHERE reviewer=? AND case_id=? AND note_id=? AND ticket=? AND digest=?
    AND instr(note || pending || coalesce(seen, ''), char(0)) = 0
`;

// A withheld display checkpoints access only. The ticket itself always belongs
// to a specific publication, including when that publication records an outage.
function checkRow(row, caseId, id, head) {
  if (!row) throw new Error('Unknown or stale display ticket');
  const note = JSON.parse(row.note);
  if (!exact(note, ['id', 'instance', 'version', 'opening', 'baseline', 'select', 'grant', 'confirmed']) ||
      note.id !== id || !name(note.instance) || !Number.isSafeInteger(note.version) || note.version < 1 ||
      !exact(note.opening, ['case', 'revision', 'fingerprint', 'digest']) || note.opening.case !== caseId ||
      !Number.isSafeInteger(note.opening.revision) || note.opening.revision < 1 || note.opening.revision > 256 ||
      !pin(note.opening.fingerprint) || !pin(note.opening.digest) || !pin(note.baseline) || !fields.has(note.select) ||
      (note.grant !== 'none' && !fields.has(note.grant)) ||
      (note.confirmed !== null && !fields.has(note.confirmed)) || encodeChallenge(note) !== row.note) {
    throw new Error('Invalid stored display note');
  }
  const { instance, opening, baseline, select, grant, confirmed } = note;
  const eligible = (grant === 'both' || grant === select) && confirmed === select;
  if (eligible) {
    const prefix = head.pins.slice(0, opening.revision);
    if (prefix.length !== opening.revision || prefix.at(-1) !== opening.fingerprint ||
        !prefix.includes(baseline) || hash(['premisewire/run-feed/1', caseId, prefix]) !== opening.digest) {
      throw new Error('Stored note differs from the published history');
    }
  }
  const revision = eligible ? head.revision : null;
  const digest = eligible ? head.digest : null;
  const tag = hash(['premisewire/review-display/1', id, instance, opening, baseline, select,
    grant, confirmed, revision, digest]);
  if (encodeChallenge({ grant, confirmed, revision, digest, tag }) !== row.pending ||
      ![0, 1].includes(row.confirmed) || (row.confirmed === 1 && row.seen !== row.pending)) {
    throw new Error('Inconsistent display checkpoint');
  }
  return note;
}

export function _databaseURL(path) {
  if (typeof path !== 'string' || ['', ':memory:', '-'].includes(path) || !statSync(path).isFile()) {
    throw new Error('Expected an existing local turn store');
  }
  return pathToFileURL(realpathSync.native(path)).href;
}

/** Private host state. Check once before and again after verifying the queue's evidence. */
export function pendingReviews(path, host) {
  return _pendingReviews(path, host);
}

/** Internal guard for an arrival read in the final review transaction. */
export function _pendingReviews(path, host, checkArrival) {
  const db = new DatabaseSync(_databaseURL(path) + '?mode=ro', { readOnly: true });
  try {
    db.exec('PRAGMA busy_timeout=5000; BEGIN');
    const reviews = _pendingSnapshot(db, host);
    checkArrival?.(db);
    db.exec('COMMIT');
    return reviews;
  } finally {
    db.close();
  }
}

/** Validate the pinned ticket set in the caller's open transaction. */
export function _pendingSnapshot(db, host) {
  const { caseId, reviewer, tickets } = request(host, true);
  const { expected } = host;
  if (!pin(expected)) throw new Error('Expected a trusted publication digest');
  const head = publication(db, caseId);
  if (head.digest !== expected) throw new Error('Review publication changed');
  const find = db.prepare(displayQuery + ' AND confirmed=0');
  const reviews = [];
  for (const [id, ticket] of tickets) {
    const row = find.get(reviewer, caseId, id, ticket, expected);
    const note = checkRow(row, caseId, id, head);
    const seen = row.seen === null ? null : JSON.parse(row.seen);
    if (row.seen !== null && (!seen || encodeChallenge(seen) !== row.seen)) {
      throw new Error('Invalid prior display');
    }
    reviews.push({ reviewer, note: { ...note, seen } });
  }
  return reviews;
}

/** Save or replay the current tickets for one authenticated reviewer and case. */
export function confirmDisplay(path, host) {
  const { caseId, reviewer, tickets } = request(host);
  const db = new DatabaseSync(_databaseURL(path) + '?mode=rw');
  try {
    db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON; BEGIN IMMEDIATE');
    const head = publication(db, caseId);
    const find = db.prepare(displayQuery);
    const save = db.prepare(`
      UPDATE review_displays SET seen=pending, confirmed=1
      WHERE reviewer=? AND case_id=? AND note_id=? AND ticket=? AND digest=? AND confirmed=0
    `);
    const results = [];
    for (const [id, ticket] of tickets) {
      const key = [reviewer, caseId, id, ticket, head.digest];
      const row = find.get(...key);
      checkRow(row, caseId, id, head);
      if (!row.confirmed && save.run(...key).changes !== 1) throw new Error('Display changed');
      results.push({ id, outcome: row.confirmed ? 'duplicate' : 'saved' });
    }
    db.exec('COMMIT');
    return results;
  } catch (error) {
    try { db.exec('ROLLBACK'); } catch { /* SQLite may have rolled back already. */ }
    throw error;
  } finally {
    db.close();
  }
}
