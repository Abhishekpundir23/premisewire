/** Confirm only the rows the trusted host actually displayed, in one SQLite transaction. */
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

// Snapshot the host inputs before taking the writer lock.
function request(host) {
  if (!exact(host, ['caseId', 'reviewer', 'shown'])) throw new Error('Expected a display confirmation');
  const { caseId, reviewer, shown } = host;
  const size = Array.isArray(shown) ? shown.length : 0;
  if (!name(caseId) || !name(reviewer) || size < 1 || size > 256 ||
      Reflect.ownKeys(shown).length !== size + 1) {
    throw new Error('Expected a case, reviewer and 1 to 256 displayed rows');
  }
  const tickets = new Map();
  for (let i = 0; i < size; i++) {
    if (!Object.hasOwn(shown, i)) throw new Error('Missing displayed row');
    const row = shown[i];
    if (!exact(row, ['id', 'ticket'])) throw new Error('Expected a display ID and ticket');
    const { id, ticket } = row;
    if (!name(id) || !pin(ticket) || tickets.has(id)) throw new Error('Invalid or repeated display row');
    tickets.set(id, ticket);
  }
  return { caseId, reviewer, tickets };
}

function publication(db, caseId) {
  if (db.prepare('PRAGMA application_id').get().application_id !== application ||
      db.prepare('PRAGMA user_version').get().user_version !== 2) {
    throw new Error('Expected a PremiseWire turn store v2');
  }
  const head = db.prepare(`
    SELECT revision, fingerprint, digest, pins FROM heads JOIN observer_streams USING(case_id)
    WHERE case_id=? AND typeof(revision)='integer'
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
}

/** Save or replay the current tickets for one authenticated reviewer and case. */
export function confirmDisplay(path, host) {
  const { caseId, reviewer, tickets } = request(host);
  if (typeof path !== 'string' || ['', ':memory:', '-'].includes(path) || !statSync(path).isFile()) {
    throw new Error('Expected an existing local turn store');
  }
  const db = new DatabaseSync(pathToFileURL(realpathSync.native(path)).href + '?mode=rw');
  try {
    db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON; BEGIN IMMEDIATE');
    const head = publication(db, caseId);
    const find = db.prepare(`
      SELECT note, pending, seen, confirmed FROM review_displays
      WHERE reviewer=? AND case_id=? AND note_id=? AND ticket=? AND digest=?
    `);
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
