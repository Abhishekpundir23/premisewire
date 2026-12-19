/** Recheck a desk's subscriptions against the previous and current release tables. */
import { createHash } from 'node:crypto';
import { isDeepStrictEqual, types } from 'node:util';
import { encodeChallenge } from './challenge.mjs';
import { _tableApproval, decideTable } from './interval-policy.mjs';
import { checkedReviewHistory } from './observer.mjs';

function record(value) {
  return value !== null && typeof value === 'object' && !types.isProxy(value) &&
    [Object.prototype, null].includes(Object.getPrototypeOf(value));
}

function data(value, key) {
  const field = Object.getOwnPropertyDescriptor(value, key);
  return field?.enumerable && Object.hasOwn(field, 'value');
}

function exact(value, keys) {
  return record(value) && Reflect.ownKeys(value).length === keys.length &&
    keys.every(key => data(value, key));
}

function dense(value, size) {
  return !types.isProxy(value) && Array.isArray(value) &&
    Object.getPrototypeOf(value) === Array.prototype && value.length <= size &&
    Reflect.ownKeys(value).length === value.length + 1;
}

function list(value, limit) {
  if (!dense(value, limit) || !value.length) throw new Error('Invalid rollout list');
  const items = [];
  for (let i = 0; i < value.length; i++) {
    if (!data(value, i)) throw new Error('Invalid rollout item');
    items.push(value[i]);
  }
  return items;
}

function snapshot(host) {
  if (!record(host) || !data(host, 'grant')) throw new Error('Expected a rollout grant');
  if (['none', 'status', 'receipt'].includes(host.grant)) return null;
  if (host.grant !== 'both' ||
      !exact(host, ['grant', 'before', 'after', 'prior_revision', 'notes'])) {
    throw new Error('Expected complete rollout authority');
  }
  const before = _tableApproval(host.before), after = _tableApproval(host.after);
  const revision = host.prior_revision;
  if (!Number.isSafeInteger(revision) || revision < before.opening.revision || revision > 256 ||
      before.case !== after.case || before.reviewer !== after.reviewer ||
      !isDeepStrictEqual(before.opening, after.opening) || before.epoch >= after.epoch ||
      before.table.artifact === after.table.artifact ||
      !isDeepStrictEqual(before.table.goals, after.table.goals)) {
    throw new Error('Expected two ordered approvals for one reviewer, case and opening');
  }
  const seen = new Set();
  const notes = list(host.notes, 64).map(note => {
    if (!exact(note, ['id', 'goals']) || typeof note.id !== 'string' ||
        !/^[a-z][a-z0-9_-]{0,47}$/.test(note.id) || seen.has(note.id)) {
      throw new Error('Expected distinct rollout note IDs');
    }
    seen.add(note.id);
    const goals = list(note.goals, 32);
    if (!goals.every(goal => after.table.goals.includes(goal)) || new Set(goals).size !== goals.length) {
      throw new Error('Expected distinct approved goals per note');
    }
    return { id: note.id, goals };
  });
  return { before, after, revision, notes };
}

function stamp(kind, value) {
  return createHash('sha256').update('premisewire/' + kind + '/1\n')
    .update(encodeChallenge(value)).update('\n').digest('hex');
}

function compare(previous, current, notes, before) {
  const after = stamp('decision-table', current);
  const old = new Map(previous.answers.map(a => [a.goal, a.status]));
  const live = new Map(current.answers.map(a => [a.goal, a.status]));
  return {
    action: 'checked', case: current.case, reviewer: current.reviewer, epoch: current.epoch,
    evidence_changed: previous.digest !== current.digest,
    comparison: stamp('rollout', { before, after, notes }),
    notes: notes.map(({ id, goals }) => {
      const changes = goals.filter(g => old.get(g) !== live.get(g))
        .map(goal => ({ goal, before: old.get(goal), after: live.get(goal) }));
      if (changes.length) return { id, action: 'reopen', changes };
      return { id, action: 'renew', changes,
        receipt: stamp('note-renewal', { before, after, id, goals }) };
    }),
  };
}

// Traverse only the bounded local shape. Reject hidden additions, sparse arrays,
// getters and proxies without consulting any methods on the proposed report.
function matches(local, proposed) {
  if (Array.isArray(local)) {
    return dense(proposed, local.length) && proposed.length === local.length &&
      local.every((item, i) => data(proposed, i) && matches(item, proposed[i]));
  }
  if (typeof local !== 'object') return local === proposed;
  const keys = Object.keys(local);
  return exact(proposed, keys) && keys.every(key => matches(local[key], proposed[key]));
}

const byteLength = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(Uint8Array.prototype),
  'byteLength').get;

function received(bytes) {
  if (!types.isUint8Array(bytes) || byteLength.call(bytes) !== 32) return null;
  const copy = Buffer.alloc(32);
  copy.set(bytes);
  return copy.toString('hex');
}

function check(authority, loadFeed, loadTable, loadStamp, verify, proposed) {
  const denied = { action: 'deny' };
  const initial = snapshot(authority());
  if (!initial) return denied;
  const active = () => isDeepStrictEqual(initial, snapshot(authority()));
  const { before, after, revision, notes } = initial;

  const feed = loadFeed();
  if (!active()) return denied;
  // Check the old checkpoint against the new history, including outages.
  const samples = checkedReviewHistory(feed, { caseId: after.case, expected: after.expected,
    openings: [{ opening: after.opening, seen: { revision, digest: before.expected } }] });
  if (samples[after.opening.revision - 1]?.status !== 'supported') {
    throw new Error('Expected a passing opening capture');
  }
  const latest = { case: after.case, digest: after.expected, format: 'premisewire/run-feed/1', samples };
  const prior = { ...latest, digest: before.expected, samples: samples.slice(0, revision) };

  const first = loadTable(before.table.artifact);
  if (!active()) return denied;
  const previous = decideTable(() => before, () => prior, () => first);
  const second = loadTable(after.table.artifact);
  if (!active()) return denied;
  const current = decideTable(() => after, () => latest, () => second);

  const saved = received(loadStamp());
  if (!active()) return denied;
  const oldStamp = stamp('decision-table', previous);
  const report = compare(previous, current, notes, oldStamp);
  const differs = verify && saved === oldStamp && !matches(report, proposed);
  if (!active()) return denied;
  if (saved !== oldStamp) throw new Error('table delivery differs');
  if (differs) throw new Error('rollout delivery differs');
  return report;
}

/** Rebuild both decisions. Renew only notes whose selected answers still match. */
export function checkRollout(authority, loadFeed, loadTable, loadStamp) {
  return check(authority, loadFeed, loadTable, loadStamp, false);
}

/** Return only the locally reconstructed report, after checking every field. */
export function verifyRollout(proposed, authority, loadFeed, loadTable, loadStamp) {
  return check(authority, loadFeed, loadTable, loadStamp, true, proposed);
}
