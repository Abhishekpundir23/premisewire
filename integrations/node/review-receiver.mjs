/** Receive review offers and withdrawals at an independently provisioned SQLite desk. */
import { randomBytes } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';
import { _checkStore, _databaseURL, _pendingSnapshot } from './review-desk.mjs';
import {
  agreement, decode, exact, hash, identifier, identity, pin, route, routeScope,
  unavailable, withdrawalAck,
} from './review-wire.mjs';

// Same rows as Python ReviewExchange. No fields or producer tickets cross the wire.
const arrivals = `CREATE TABLE IF NOT EXISTS review_exchanges (
  request TEXT PRIMARY KEY NOT NULL,
  route TEXT NOT NULL,
  offer TEXT NOT NULL,
  local TEXT NOT NULL,
  binding TEXT NOT NULL
)`;
const withdrawals = `CREATE TABLE IF NOT EXISTS review_withdrawals (
  request TEXT NOT NULL,
  route TEXT NOT NULL,
  offer TEXT NOT NULL,
  PRIMARY KEY (request, route, offer)
)`;

function target(request, host) {
  if (!exact(host, route) && !exact(host, [...identity, 'database'])) throw unavailable();
  // Do not follow changes to the caller's route, path or selection while awaiting the peer.
  const local = { ...host };
  const scope = routeScope(request, local);
  const url = _databaseURL(local.database);
  local.database = fileURLToPath(url);
  return { request, scope, url, host: local };
}

// Even a receipt lookup can be the first opener after a process exit. Allow
// SQLite to recover a hot journal, but only take a writer lock to change state.
function transaction(desk, write, work) {
  const db = new DatabaseSync(desk.url + '?mode=rw');
  try {
    db.exec('PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL; PRAGMA foreign_keys=ON');
    db.exec(write ? 'BEGIN IMMEDIATE' : 'BEGIN');
    _checkStore(db);
    const result = work(db);
    db.exec('COMMIT');
    return result;
  } finally {
    db.close();
  }
}

function exists(db, name) {
  return db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?").get(name);
}

function binding({ request, scope }, offer, local) {
  return hash(['premisewire/review-exchange/1', request, scope, offer, local]);
}

function lookup(db, desk) {
  if (!exists(db, 'review_exchanges')) return;
  // Node 22 may truncate SQLite text at NUL. Reject corrupted rows rather
  // than treating an invalid record as a missing arrival.
  const row = db.prepare(`SELECT route,offer,local,binding,
    instr(route || offer || local || binding, char(0)) AS nul
    FROM review_exchanges WHERE request=?`).get(desk.request);
  if (row && (row.nul !== 0 || row.route !== desk.scope || !pin(row.offer) || !pin(row.local) ||
      binding(desk, row.offer, row.local) !== row.binding)) throw unavailable();
  return row;
}

function active(db, { request, scope }, id) {
  if (exists(db, 'review_withdrawals') &&
      db.prepare('SELECT 1 FROM review_withdrawals WHERE request=? AND route=? AND offer=?')
        .get(request, scope, id)) throw unavailable();
}

function receipt(row, expected) {
  if (!row || (expected !== undefined && expected !== row.offer)) throw unavailable();
  return { format: 'premisewire/review-received/1', id: row.offer };
}

function snapshot(desk, slots) {
  const { request, host } = desk;
  const { caseId, reviewer, expected } = host;
  const { review, pending, values } = agreement(request, slots, host);
  return {
    review, values, queue: { caseId, reviewer, expected, pending },
    local: hash(['premisewire/review-recipient/1', review, pending]),
  };
}

async function checkPeer(id, review, confirm) {
  const nonce = randomBytes(32).toString('hex');
  const response = decode(await confirm({ format: 'premisewire/review-probe/1', id, nonce }));
  if (!exact(response, ['format', 'id', 'nonce', 'review']) ||
      response.format !== 'premisewire/review-confirmation/1' ||
      response.nonce !== nonce || response.id !== id || response.review !== review) {
    throw unavailable();
  }
}

/** Recover only the receipt of a committed arrival, even after its withdrawal. */
export function reviewReceipt(request, host) {
  try {
    const desk = target(request, host);
    return transaction(desk, false, db => receipt(lookup(db, desk)));
  } catch {
    throw unavailable();
  }
}

/** Record an authenticated notice even when the original offer has yet to arrive. */
export function withdrawReview(request, notice, host) {
  try {
    const desk = target(request, host);
    const packet = decode(notice);
    if (!exact(packet, ['format', 'id']) || packet.format !== 'premisewire/review-withdrawal/1' ||
        !pin(packet.id)) throw unavailable();
    const id = packet.id;
    transaction(desk, true, db => {
      db.exec(withdrawals);
      db.prepare(`INSERT INTO review_withdrawals(request,route,offer) VALUES (?,?,?)
        ON CONFLICT(request,route,offer) DO NOTHING`).run(request, desk.scope, id);
    });
    return withdrawalAck(request, desk.scope, id);
  } catch {
    throw unavailable();
  }
}

/** Record one arrival. Retries recover only an exact earlier receipt without a probe. */
export async function acceptReview(request, offer, slots, host, confirm, encoding = 'json') {
  try {
    const desk = target(request, host);
    const id = identifier(offer, encoding);
    const saved = transaction(desk, false, db => {
      const row = lookup(db, desk);
      if (!row) active(db, desk, id);
      return row;
    });
    if (saved) return receipt(saved, id);
    let current;
    try {
      current = snapshot(desk, slots);
      await checkPeer(id, current.review, confirm);
    } catch {
      // A different worker may have committed this arrival during the wait.
      return transaction(desk, false, db => receipt(lookup(db, desk), id));
    }
    return transaction(desk, true, db => {
      const winner = lookup(db, desk);
      if (winner) return receipt(winner, id);
      active(db, desk, id);
      _pendingSnapshot(db, current.queue);
      db.exec(arrivals);
      db.prepare(`INSERT INTO review_exchanges(request,route,offer,local,binding)
        VALUES (?,?,?,?,?)`).run(request, desk.scope, id, current.local,
        binding(desk, id, current.local));
      return receipt({ offer: id });
    });
  } catch {
    throw unavailable();
  }
}

/** Ask the producer again, then check the pinned tickets and notice in one local snapshot. */
export async function readReview(request, slots, host, confirm) {
  try {
    const desk = target(request, host);
    const saved = transaction(desk, false, db => {
      const row = lookup(db, desk);
      if (!row) throw unavailable();
      active(db, desk, row.offer);
      return row;
    });
    const current = snapshot(desk, slots);
    if (current.local !== saved.local) throw unavailable();
    await checkPeer(saved.offer, current.review, confirm);
    return transaction(desk, false, db => {
      if (lookup(db, desk)?.binding !== saved.binding) throw unavailable();
      active(db, desk, saved.offer);
      _pendingSnapshot(db, current.queue);
      return current.values;
    });
  } catch {
    throw unavailable();
  }
}
