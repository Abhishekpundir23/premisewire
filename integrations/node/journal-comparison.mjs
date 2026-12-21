/** Compare what two independently pinned desks observed, from their empty journals. */
import { createHash } from 'node:crypto';
import { isUint8Array } from 'node:util/types';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { citations, dependencies } from './journal-citations.mjs';
import { Watch } from './watch.mjs';

const LIMIT = 1024 * 1024;
const idOf = event => event.agent + ':' + event.seq;
const byWriter = (a, b) => a.agent === b.agent ? a.seq - b.seq : a.agent < b.agent ? -1 : 1;

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function context(left, right, options) {
  check(Journal.isJournal(left) && Journal.isJournal(right), 'Expected two checked journals');
  check(left.policyId === right.policyId, 'Different journal policies');
  check(options && typeof options === 'object' &&
    [Object.prototype, null].includes(Object.getPrototypeOf(options)) &&
    Reflect.ownKeys(options).length === 2, 'Expected exactly two journal pins');
  for (const [key, journal] of [['left_target', left], ['right_target', right]]) {
    const field = Object.getOwnPropertyDescriptor(options, key);
    check(field && Object.hasOwn(field, 'value') && field.value === journal.pin,
      'Journal does not match its trusted target');
  }
}

// A fork also changes the predecessor of subsequent records from that writer.
// Report the earliest incompatible sequence, even when saves arrived out of order.
function records(left, right) {
  const left_only = { count: 0, first: null }, right_only = { count: 0, first: null };
  const forks = { count: 0, first: null };
  const union = new Map([...left, ...right]);
  for (const row of [...union.values()].sort(byWriter)) {
    const id = idOf(row), a = left.get(id), b = right.get(id);
    if (a && b && a.kind === b.kind && a.value === b.value &&
        a.evidence === b.evidence && a.prev === b.prev) continue;
    const issue = !a ? right_only : !b ? left_only : forks;
    issue.count++;
    issue.first ??= id;
  }
  return { left_only, right_only, forks };
}

function publication(left, right) {
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const a = left[i], b = right[i];
    if (a && b && a.kind === b.kind && a.events.length === b.events.length &&
        a.events.every((id, n) => id === b.events[n])) continue;
    return { at: i + 1, left: structuredClone(a ?? null), right: structuredClone(b ?? null) };
  }
  return null;
}

function trace(journal, goal) {
  const target = journal.pin;
  const { watch, report } = Watch.replay(journal, [goal], { target });
  const receipt = createHash('sha256').update(encode(watch.receipt(goal))).digest('hex');
  const index = new Map(journal.events.map(event => [idOf(event), event]));
  const needed = dependencies(journal.policy, goal);
  const gaps = [], evidence = [], verdict = [];
  let before = report.answers[goal].before;
  for (const [i, step] of report.steps.entries()) {
    const at = i + 1;
    if (step.kind === 'gap') gaps.push(at);
    if (!Object.hasOwn(step.changes, goal)) continue;
    const after = step.changes[goal].status;
    const row = { at, kind: step.kind, before, after, ...citations(step.events, index, needed) };
    evidence.push(row);
    if (before !== after) verdict.push(row);
    before = after;
  }
  const summary = {
    receiver: journal.receiver, target, steps: report.steps.length, events: report.events,
    gaps, after: report.answers[goal].after, receipt,
  };
  return { index, summary, evidence, verdict };
}

// Compare net changes from the same empty set. A withdrawal's own ID and
// explanation identify its source but do not enter the active fact set.
function sameEvidence(a, b, left, right) {
  return a.added.length === b.added.length && a.withdrawn.length === b.withdrawn.length &&
    a.withdrawn.every(({ id }, i) => id === b.withdrawn[i].id) &&
    a.added.every((id, i) => {
      if (id !== b.added[i]) return false;
      const x = left.get(id), y = right.get(id);
      return x.value === y.value && x.evidence === y.evidence;
    });
}

function compareChanges(left, right, same, gaps, sameClosing) {
  let first = null;
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const a = left[i], b = right[i];
    if (a && b && same(a, b)) continue;
    first = { index: i + 1, left: structuredClone(a ?? null), right: structuredClone(b ?? null) };
    break;
  }
  // A gap can hide transitions even when the visible sequences match.
  const result = !sameClosing ? 'different' : gaps ? 'uncertain' : first ? 'different' : 'same';
  return { result, first };
}

/** Compare all records, publication order, observed evidence and verdicts separately. */
export function compareJournals(left, right, goal, options) {
  check(arguments.length === 4, 'Expected two journals, a goal and pins');
  context(left, right, options);
  const a = trace(left, goal), b = trace(right, goal);
  const gaps = a.summary.gaps.length > 0 || b.summary.gaps.length > 0;
  return {
    format: 'premisewire/journal-comparison/1', policy: left.policyId, goal,
    left: a.summary, right: b.summary, records: records(a.index, b.index),
    publication: publication(left.boundaries, right.boundaries),
    evidence: compareChanges(a.evidence, b.evidence,
      (x, y) => sameEvidence(x, y, a.index, b.index), gaps, a.summary.receipt === b.summary.receipt),
    verdict: compareChanges(a.verdict, b.verdict,
      (x, y) => x.after === y.after, gaps, a.summary.after === b.summary.after),
  };
}

/** Require exact canonical bytes. Return only the locally recomputed comparison. */
export function verifyComparison(data, left, right, goal, options) {
  check(arguments.length === 5 && isUint8Array(data) && data.byteLength <= LIMIT,
    'Expected a journal comparison of at most 1 MiB');
  const result = compareJournals(left, right, goal, options);
  check(Buffer.from(encode(result)).equals(data), 'Journal comparison differs from local histories');
  return result;
}
