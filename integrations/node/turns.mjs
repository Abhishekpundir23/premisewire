/** Finish one turn in an existing local PremiseWire turn store. */
import { realpathSync, statSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { pathToFileURL } from 'node:url';
import { isAsyncFunction, isGeneratorFunction } from 'node:util/types';
import { encodeChallenge } from './challenge.mjs';
import { openClarification } from './clarify.mjs';

const application = 0x50575431; // PWT1
const closed = new Set(['cancelled', 'replaced', 'expired', 'revoked', 'skipped', 'unsupported']);
const validId = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);

function expired(row, clock) {
  const now = clock();
  if (![now, row.expires_at].every(n => Number.isSafeInteger(n) && n >= 0)) {
    throw new Error('Expected integer Unix milliseconds');
  }
  return now >= row.expires_at;
}

// Serialize only the state transitions. No SQLite lock spans the evidence callbacks.
function transition(db, session, turn, version, decide) {
  db.exec('BEGIN IMMEDIATE');
  try {
    if (db.prepare('PRAGMA application_id').get().application_id !== application ||
        db.prepare('PRAGMA user_version').get().user_version !== version) {
      throw new Error(`Expected a PremiseWire turn store v${version}`);
    }
    const row = db.prepare(
      'SELECT state, question, permission, expires_at, successor FROM turns WHERE turn=? AND session=?'
    ).get(turn, session);
    if (!row) throw new Error('Unknown clarification turn');
    const state = decide(row);
    if (state !== row.state) {
      const written = db.prepare(
        'UPDATE turns SET state=? WHERE turn=? AND session=? AND state=?'
      ).run(state, turn, session, row.state);
      if (written.changes !== 1) throw new Error('Could not update clarification turn');
    }
    db.exec('COMMIT');
    return { row, state };
  } catch (error) {
    try { db.exec('ROLLBACK'); } catch { /* SQLite may have already rolled back. */ }
    throw error;
  }
}

function restore(row, turn) {
  const q = JSON.parse(row.question);
  const handle = openClarification({
    caseId: q.case, baseline: q.baseline, observed: q.observed,
    anchor: q.anchor, mode: q.mode, turn,
  });
  if (encodeChallenge(handle.question) !== row.question) {
    throw new Error('Stored question does not match the turn');
  }
  return handle;
}

// A revision belongs to the host. The question on the wire stays unchanged.
// Run this under the same writer lock as the claim or final outcome.
function publication(db, question, claimedRevision) {
  const row = db.prepare(`
    SELECT b.case_id, b.revision AS bound, h.revision, h.fingerprint
    FROM bindings b JOIN heads h ON h.case_id=b.case_id
    WHERE b.turn=? AND typeof(b.revision)='integer' AND typeof(h.revision)='integer'
  `).get(question.turn);
  if (!row || row.case_id !== question.case ||
      !Number.isSafeInteger(row.bound) || row.bound < 1 ||
      !Number.isSafeInteger(row.revision) || row.revision < row.bound ||
      (claimedRevision !== undefined && row.bound !== claimedRevision) ||
      (row.fingerprint !== null &&
        (typeof row.fingerprint !== 'string' || !/^[0-9a-f]{64}$/.test(row.fingerprint))) ||
      (row.revision === row.bound && row.fingerprint !== question.observed)) {
    throw new Error('Invalid clarification binding or published head');
  }
  // Even a return to the old fingerprint represents a newer publication.
  if (row.revision === row.bound) return { revision: row.bound };
  return { blocked: row.fingerprint === null ? 'unavailable' : 'superseded' };
}

export function finishTurn(path, host) {
  return finish(path, host, 1);
}

export function finishTrackedTurn(path, host) {
  return finish(path, host, 2);
}

function finish(path, host, version) {
  const { session, turn, clock = Date.now } = host;
  if (!validId(session) || !validId(turn)) throw new Error('Invalid session or turn ID');
  if (typeof clock !== 'function' || isAsyncFunction(clock) || isGeneratorFunction(clock)) {
    throw new Error('Expected a synchronous millisecond clock');
  }
  if (typeof path !== 'string' || ['', ':memory:', '-'].includes(path) || !statSync(path).isFile()) {
    throw new Error('Expected an existing local turn store');
  }
  // Encode literal punctuation in filenames. mode=rw forbids creating a missing store.
  const db = new DatabaseSync(pathToFileURL(realpathSync.native(path)).href + '?mode=rw');
  try {
    db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL');
    const update = decide => transition(db, session, turn, version, decide);
    let handle, revision;
    const claim = update(row => {
      if (row.state !== 'pending') throw new Error('Clarification turn already consumed');
      if (row.successor !== null) throw new Error('Pending turn has a successor');
      if (expired(row, clock)) return 'expired';
      if (version === 2) {
        handle = restore(row, turn);
        const check = publication(db, handle.question);
        if (check.blocked) return check.blocked;
        revision = check.revision;
      }
      return 'claimed';
    });
    if (claim.state !== 'claimed') return { outcome: claim.state, answer: null };

    // Even invalid replies consume the claim. Never persist answers or replay a read.
    try {
      handle ??= restore(claim.row, turn);
      const result = handle.finish(host.wire, {
        state: 'active', grant: claim.row.permission, confirmed: host.confirmed,
        get load() { return host.load; },
        get latest() { return host.latest; },
      });
      const final = update(row => {
        if (closed.has(row.state)) return row.state;
        if (row.state !== 'claimed' || row.question !== claim.row.question ||
            row.permission !== claim.row.permission || row.expires_at !== claim.row.expires_at ||
            row.successor !== null) {
          throw new Error('Clarification claim changed');
        }
        if (expired(row, clock)) return 'expired';
        if (version === 2 && result.outcome === 'answered') {
          const check = publication(db, handle.question, revision);
          if (check.blocked) return check.blocked;
        }
        return result.outcome;
      });
      return final.state === result.outcome ? result : { outcome: final.state, answer: null };
    } catch (error) {
      try {
        update(row => row.state === 'claimed' ? 'failed' : row.state);
      } catch { /* A failed recording leaves the original claim closed. */ }
      throw error;
    }
  } finally {
    db.close();
  }
}
