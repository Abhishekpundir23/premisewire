/** Plan and verify one further archive question after a complete, uncertain build answer. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { verifyBuildAnswer } from './build-answer.mjs';
import {
  _buildBytes, _buildEvidence, _buildPartitions, _buildPositions, _buildSnapshot as snapshot,
} from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

const LIMIT = 4096;
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const hash = value => digest(encode(value));
const positive = n => Number.isSafeInteger(n) && n > 0;
const relation = (a, b) => a < b ? 'before' : a > b ? 'after' : 'together';

// An unmarked job either joins an existing save or creates one in any slot.
// The table only depends on the width, which the build reader caps at 16.
const extensions = [];
function extend(k, remaining) {
  if (!remaining) return 1n;
  const row = extensions[remaining] ??= [];
  return row[k] ??= BigInt(k) * extend(k, remaining - 1) +
    BigInt(k + 1) * extend(k + 1, remaining - 1);
}

// Project onto the two to four distinct jobs in the comparisons. Enumerate
// only contiguous ranks on that projection, then restore the other jobs.
function restricted(width, checks) {
  const marked = [...new Set(checks.flatMap(c => c.jobs))];
  const ranks = [];
  let total = 0n;
  function visit() {
    if (ranks.length === marked.length) {
      const k = Math.max(...ranks) + 1;
      if (new Set(ranks).size !== k) return;
      for (const { jobs: [i, j], answer } of checks) {
        if (relation(ranks[marked.indexOf(i)], ranks[marked.indexOf(j)]) !== answer) return;
      }
      total += extend(k, width - marked.length);
      return;
    }
    for (let r = 0; r < marked.length; r++) {
      ranks.push(r);
      visit();
      ranks.pop();
    }
  }
  visit();
  return total;
}

function counter(ranks, fixed) {
  const widths = new Map();
  for (const rank of ranks) {
    if (rank !== null) widths.set(rank, (widths.get(rank) ?? 0) + 1);
  }
  const free = new Map();
  if (!fixed) for (const [rank, n] of widths) free.set(rank, _buildPartitions(n));
  return checks => {
    const local = new Map();
    for (const check of checks) {
      const [x, y] = check.jobs.map(i => ranks[i - 1]);
      if (x !== y || fixed) {
        if (relation(x, y) !== check.answer) return 0;
      } else {
        if (!local.has(x)) local.set(x, []);
        local.get(x).push(check);
      }
    }
    let total = 1n;
    for (const [rank, count] of free) {
      total *= local.has(rank) ? restricted(widths.get(rank), local.get(rank)) : count;
    }
    if (!Number.isSafeInteger(Number(total))) throw new Error('Unsafe build history count');
    return Number(total);
  };
}

function choose(prior, view) {
  const { left, right } = view;
  // A verified uncertain answer implies compatible captures. Sorting the
  // two indices lexicographically refines both orders simultaneously.
  const stride = 1 + Math.max(...right.first);
  const joint = left.first.map((t, i) => t === null ? null : t * stride + right.first[i]);
  const shared = counter(joint, left.mode === 'commits' || right.mode === 'commits');
  const count = { left: counter(left.first, false), right: counter(right.first, false) };
  const first = { ...prior.question, answer: prior.answer };
  const original = prior.updated;
  let candidates = 0, best, settled = -1, weight = 0n;
  for (let i = 1; i < joint.length; i++) {
    for (let j = i + 1; j <= joint.length; j++) {
      for (const side of ['left', 'right']) {
        const desk = view[side], t = desk.first[i - 1];
        if (desk.mode !== 'snapshots' || t === null || t !== desk.first[j - 1]) continue;
        const jobs = [i, j];
        const additional = side === first.side ? jobs.filter(n => !first.jobs.includes(n)).length : 2;
        if (!additional) continue;
        candidates++;
        const question = { side, jobs, interval: [t - 1, t] };
        const outcomes = {};
        let n = 0, mass = 0n;
        for (const answer of ['before', 'together', 'after']) {
          const next = { ...question, answer };
          const { left, right } = {
            ...original, [side]: count[side](side === first.side ? [first, next] : [next]),
          };
          const common = shared([first, next]);
          const evidence = _buildEvidence(left, right, common);
          outcomes[answer] = { left, right, shared: common, evidence };
          if (evidence !== 'uncertain') {
            n++;
            mass += BigInt(left) * BigInt(right);
          }
        }
        // Iteration order breaks the remaining ties by i, j and left first.
        if (n > settled || (n === settled && (mass > weight ||
            (mass === weight && additional < best.additional)))) {
          best = { additional, question, outcomes };
          settled = n;
          weight = mass;
        }
      }
    }
  }
  if (!best) throw new Error('No remaining build question');
  return { format: 'premisewire/build-followup/1', first: hash(prior), original, candidates, ...best };
}

function synchronous(lookup) {
  if (typeof lookup !== 'function' || isProxy(lookup) ||
      isAsyncFunction(lookup) || isGeneratorFunction(lookup)) {
    throw new Error('Expected a synchronous archive lookup');
  }
}

function readFirst(first, explanation, left, right, expected, grant, lookup) {
  synchronous(lookup);
  let row;
  const prior = verifyBuildAnswer(first, explanation, left, right, expected, grant, () => {
    row = snapshot(lookup(), LIMIT);
    return row;
  });
  if (prior.answer === null || prior.updated.evidence !== 'uncertain') {
    throw new Error('Expected a complete first answer with uncertain evidence');
  }
  return { prior, row };
}

function packet(data) {
  const bytes = _buildBytes(data, 'follow-up');
  if (bytes.length > LIMIT) throw new Error('Expected a packet of at most 4096 bytes');
  return bytes;
}

function pin(data) {
  const bytes = packet(data);
  return value => {
    if (!bytes.equals(packet(data)) || (value && !bytes.equals(Buffer.from(encode(value))))) {
      throw new Error('Build follow-up differs from the checked inputs');
    }
    return value;
  };
}

/** Recheck the earlier answer and select one new pair without opening its archive. */
export function planBuildFollowup(first, explanation, left, right, expected, grant, lookup) {
  if (arguments.length !== 7) throw new Error('Expected a first answer and its verification inputs');
  const { prior } = readFirst(first, explanation, left, right, expected, grant, lookup);
  return choose(prior, _buildPositions(left, right, expected));
}

export function verifyBuildFollowup(data, ...args) {
  if (arguments.length !== 8) throw new Error('Expected a follow-up packet and its planning inputs');
  return pin(data)(planBuildFollowup(...args));
}

function authorize(plan, grant) {
  const permit = snapshot(grant, LIMIT);
  const { archive, revision, record } = permit ?? {};
  if (typeof archive !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(archive) ||
      !positive(revision) || typeof record !== 'string' || !/^[0-9a-f]{64}$/.test(record) ||
      encode(permit) !== encode({
        format: 'premisewire/build-lookup/1', explanation: digest(packet(plan)), archive, revision, record,
      })) throw new Error('Expected a grant for this follow-up');
  return permit;
}

function readNext(permit, question, lookup) {
  const { archive, revision, explanation, record } = permit;
  let row;
  try {
    row = snapshot(lookup(), LIMIT);
  } catch {
    throw new Error('Could not read the follow-up archive');
  }
  const first = row?.first;
  if (!Array.isArray(first) || first.length !== 2 || !first.every(n => n === null || positive(n)) ||
      encode(row) !== encode({
        format: 'premisewire/build-publications/1', archive, revision, explanation, question, first,
      }) || hash(row) !== record) throw new Error('Archive differs from the permitted follow-up');
  return first;
}

function consistent(row, question, positions, desk) {
  if (row.question.side !== question.side) return;
  for (const [p, i] of row.question.jobs.entries()) {
    for (const [q, j] of question.jobs.entries()) {
      const x = row.first[p], y = positions[q];
      const a = desk.first[i - 1], b = desk.first[j - 1];
      if ((i === j && x !== y) || (a !== b && x !== null && y !== null &&
          relation(a, b) !== relation(x, y))) {
        throw new Error('Inconsistent first publications at the same desk');
      }
    }
  }
}

// Reopening uses the same plan, projection and journal consistency checks.
export {
  choose as _chooseFollowup, readNext as _readPositions, consistent as _consistentPositions,
};

function answer(checkData, plan, first, explanation, left, right, expected, grant, lookup,
  nextGrant, nextLookup) {
  synchronous(nextLookup);
  const checkPlan = pin(plan), checkFirst = pin(first);
  const permit = authorize(plan, nextGrant);
  const args = [first, explanation, left, right, expected, grant, lookup];
  const { prior, row } = readFirst(...args);
  const view = _buildPositions(left, right, expected);
  const { original, question, outcomes } = checkPlan(choose(prior, view));

  function unchanged() {
    checkData();
    checkPlan();
    checkFirst();
    if (hash(snapshot(grant, LIMIT)) !== prior.grant ||
        encode(snapshot(nextGrant, LIMIT)) !== encode(permit) ||
        digest(_buildBytes(explanation, 'explanation')) !== prior.explanation) {
      throw new Error('Build inputs changed during the archive lookup');
    }
  }
  unchanged();
  if (row.question.side === question.side &&
      (row.archive !== permit.archive || row.revision !== permit.revision)) {
    throw new Error('Both answers from one desk must use the same archive revision');
  }
  const positions = readNext(permit, question, nextLookup);
  unchanged();
  // verifyBuildAnswer rechecks captures and context before invoking the
  // first reader again, then checks them again after that callback.
  readFirst(...args);
  unchanged();
  consistent(row, question, positions, view[question.side]);
  const answer = positions.includes(null) ? null : relation(...positions);
  const updated = answer === null ? original : { ...outcomes[answer], verdict: original.verdict };
  return checkData({
    format: 'premisewire/build-followup-answer/1', plan: permit.explanation, grant: hash(permit),
    answer, updated,
  });
}

/** A new grant covers only the exact plan. Read the first record on both sides of the second. */
export function answerBuildFollowup(...args) {
  if (arguments.length !== 10) throw new Error('Expected a plan, prior inputs and a second grant and reader');
  return answer(value => value, ...args);
}

export function verifyBuildFollowupAnswer(data, ...args) {
  if (arguments.length !== 11) throw new Error('Expected an answer packet and both archive requests');
  return answer(pin(data), ...args);
}
