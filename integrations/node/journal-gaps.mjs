/** Compare the histories possible between recorded gap endpoints. */
import { isUint8Array } from 'node:util/types';
import { encodeChallenge as encode } from './challenge.mjs';
import { _apply, _interval } from './changes.mjs';
import { citations, dependencies } from './journal-citations.mjs';
import { compareJournals } from './journal-comparison.mjs';
import { Journal } from './journal.mjs';

const LIMIT = 256;

// Insert each event either into an existing save (ties are atomic) or into
// a new save. Removing the last event uniquely recovers the previous partition.
function partitions(events, budget) {
  // Even a single writer permits every choice of cuts in this ordered list.
  if (2 ** (events.length - 1) > budget) return null;
  let paths = [[]];
  for (const row of events) {
    const next = [];
    for (const path of paths) {
      const last = path.findLastIndex(save => save.some(item => item.agent === row.agent));
      for (let i = Math.max(0, last); i <= path.length; i++) {
        if (i < path.length) next.push(path.with(i, [...path[i], row]));
        if (i > last) next.push(path.toSpliced(i, 0, [row]));
        if (next.length > budget) return null;
      }
    }
    paths = next;
  }
  return paths;
}

function project(journal, goal) {
  const { policy, events, boundaries } = journal;
  const { evaluate, streams: [rows] } = _interval({
    policy, events, goal, opening: {}, after_snapshot: journal.snapshot,
    before_snapshot: new Journal({ policy, receiver: journal.receiver }).snapshot,
    order: boundaries.flatMap(group => group.events),
  });
  const groups = [];
  let offset = 0, count = 1;
  for (const group of boundaries) {
    // Dropped events can be reinserted alongside the next or previous event
    // of that writer without changing either sequence. Both signs and every
    // rule path contribute, including retractions of earlier assertions.
    const relevant = rows.slice(offset, offset + group.events.length).filter(row => row.touches);
    offset += group.events.length;
    if (!relevant.length) continue;
    const paths = group.kind === 'commit' ? [[relevant]] : partitions(relevant, LIMIT / count);
    if (!paths) return { count: null };
    count *= paths.length;
    groups.push(paths);
  }
  const index = new Map(events.map(row => [row.agent + ':' + row.seq, row]));
  return { count, groups, evaluate, index, needed: dependencies(policy, goal) };
}

// Intern full net edits across both desks. Equal sequences of these edits
// from empty are equivalent to equal sequences of active evidence sets.
function edit(save, desk, tokens) {
  const { added, withdrawn } = citations(save.map(row => row.id), desk.index, desk.needed);
  if (!(added.length || withdrawn.length)) return '';
  const key = JSON.stringify([added.map(id => {
    const { value, evidence } = desk.index.get(id);
    return [id, value, evidence];
  }), withdrawn.map(row => row.id)]);
  if (!tokens.has(key)) tokens.set(key, tokens.size);
  return ',' + tokens.get(key);
}

function distinct(segments, axis) {
  // Share long stretches of ordinary commits even after an ambiguous gap.
  let prefixes = [''], suffix = '';
  for (const alternatives of segments) {
    if (alternatives.length === 1) {
      suffix += alternatives[0][axis];
    } else {
      prefixes = prefixes.flatMap(prefix => alternatives.map(part => prefix + suffix + part[axis]));
      suffix = '';
    }
  }
  return new Set(prefixes.map(prefix => prefix + suffix));
}

function sequences(desk, tokens) {
  let active = new Map(), status = 'unknown';
  const segments = [];
  for (const paths of desk.groups) {
    // Every partition of this group closes with identical literal counts.
    // Replay its choices once, irrespective of how many histories led here.
    const alternatives = [];
    let closing, after;
    for (const path of paths) {
      closing = new Map(active);
      after = status;
      let evidence = '', verdict = '';
      for (const save of path) {
        for (const row of save) _apply(closing, row);
        evidence += edit(save, desk, tokens);
        const next = desk.evaluate(closing);
        if (next !== after) verdict += ',' + next;
        after = next;
      }
      alternatives.push({ evidence, verdict });
    }
    segments.push(alternatives);
    active = closing;
    status = after;
  }
  return { evidence: distinct(segments, 'evidence'), verdict: distinct(segments, 'verdict') };
}

function compare(a, b) {
  const left = a.size, right = b.size;
  let shared = 0;
  for (const key of a) if (b.has(key)) shared++;
  const result = !shared ? 'different' : left === 1 && right === 1 ? 'same' : 'uncertain';
  return { result, left, right, shared };
}

/** Independent schedules on each side. Keep the observed comparison intact. */
export function analyzeGaps(left, right, goal, options) {
  if (arguments.length !== 4) throw new Error('Expected two journals, a goal and pins');
  const observed = compareJournals(left, right, goal, options);
  const a = project(left, goal), b = project(right, goal);
  const schedules = { left: a.count, right: b.count };
  const base = { format: 'premisewire/journal-gaps/1', observed, limit: LIMIT, schedules };
  if (a.count === null || b.count === null) {
    const fallback = ({ result }) => ({ result, left: null, right: null, shared: null });
    return { ...base, evidence: fallback(observed.evidence), verdict: fallback(observed.verdict) };
  }
  const tokens = new Map();
  const x = sequences(a, tokens), y = sequences(b, tokens);
  return { ...base, evidence: compare(x.evidence, y.evidence), verdict: compare(x.verdict, y.verdict) };
}

/** Require exact canonical bytes computed from the host's original pair of journals. */
export function verifyGapAnalysis(data, left, right, goal, options) {
  if (arguments.length !== 5 || !isUint8Array(data) || data.byteLength > 1024 * 1024) {
    throw new Error('Expected a journal gap analysis of at most 1 MiB');
  }
  const result = analyzeGaps(left, right, goal, options);
  if (!Buffer.from(encode(result)).equals(data)) throw new Error('Gap analysis differs from replay');
  return result;
}
