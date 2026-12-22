/** Find the first forced conflict or one question for a build archive. */
import { _buildBytes, _buildEvidence, _buildPartitions, _buildPositions } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';

// All positions in this module, including job numbers, are one-based.
const capture = (desk, job) => desk.first[job - 1];

function relation(desk, i, j) {
  const x = capture(desk, i), y = capture(desk, j);
  if (x !== y) return x < y ? 'before' : 'after';
  return desk.mode === 'commits' ? 'together' : null;
}

function conflict({ left, right }, jobs) {
  const reason = (kind, positions) => ({
    kind, jobs: positions,
    left: positions.map(i => capture(left, i)),
    right: positions.map(i => capture(right, i)),
  });
  for (const i of jobs) {
    if (capture(left, i) === null || capture(right, i) === null) return reason('missing', [i]);
  }
  for (const i of jobs) {
    for (const j of jobs) {
      if (i >= j) continue;
      const a = relation(left, i, j), b = relation(right, i, j);
      if (a && b && a !== b) {
        return reason(a === 'together' || b === 'together' ? 'tie' : 'order', [i, j]);
      }
    }
  }
  throw new Error('Expected conflicting job records');
}

// For compatible histories the two capture indices never cross. Tying
// every job with the same two indices gives a valid shared example.
function match({ left, right }, jobs) {
  const blocks = [];
  for (const i of jobs.toSorted((i, j) =>
    capture(left, i) - capture(left, j) || capture(right, i) - capture(right, j) || i - j)) {
    const last = blocks.at(-1)?.[0];
    if (last && capture(left, i) === capture(left, last) &&
      capture(right, i) === capture(right, last)) {
      blocks.at(-1).push(i);
    } else {
      blocks.push([i]);
    }
  }
  return blocks;
}

// Prefer a question that can expose a disagreement with a known relation.
// Otherwise ask about the first pair whose order both desks lack.
function choose({ left, right }, jobs) {
  let fallback;
  for (let p = 1; p < jobs.length; p++) {
    const i = jobs[p - 1], j = jobs[p];
    const a = relation(left, i, j), b = relation(right, i, j);
    if (a && b) continue;
    if (a || b) return { i, j, side: a ? 'right' : 'left', known: a ?? b };
    fallback ??= { i, j, side: 'left', known: null };
  }
  if (!fallback) throw new Error('Expected an unresolved pair');
  return fallback;
}

// Change only the queried desk, splitting or joining adjacent saves in
// a single snapshot gap. Keep the matching example independently mutable.
function alternate(matching, i, j) {
  const blocks = matching.map(block => [...block]);
  const p = blocks.findIndex(block => block.includes(i));
  const cut = blocks[p].indexOf(j);
  if (cut >= 0) {
    blocks.splice(p, 1, blocks[p].slice(0, cut), blocks[p].slice(cut));
  } else {
    blocks.splice(p, 2, [...blocks[p], ...blocks[p + 1]].sort((x, y) => x - y));
  }
  return blocks;
}

// A tie in an unrestricted batch of n is equivalent to treating the two
// jobs as a single item. Swapping them pairs each remaining order with
// its reverse. All other batches retain their own independent choices.
function split(total, n) {
  const together = BigInt(total) / _buildPartitions(n) * _buildPartitions(n - 1);
  const before = (BigInt(total) - together) / 2n;
  return { before: Number(before), together: Number(together), after: Number(before) };
}

function branches(exact, side, known, width, common) {
  const counts = split(exact[side], width);
  const sharedCounts = known ? null : split(exact.shared, common);
  const result = {};
  for (const answer of ['before', 'together', 'after']) {
    const left = side === 'left' ? counts[answer] : exact.left;
    const right = side === 'right' ? counts[answer] : exact.right;
    const shared = known ? (known === answer ? exact.shared : 0) : sharedCounts[answer];
    const evidence = _buildEvidence(left, right, shared);
    result[answer] = { left, right, shared, evidence };
  }
  return result;
}

/** Compare evidence and project possible answers without recording any answer. */
export function explainBuild(left, right, expected) {
  if (arguments.length !== 3) throw new Error('Expected two series and a trusted context');
  const view = _buildPositions(left, right, expected);
  const { context, exact } = view;
  const report = {
    format: 'premisewire/build-explanation/1', context, exact,
    reason: null, question: null, examples: null, outcomes: null,
  };
  if (exact.evidence === 'same') return report;
  const jobs = view.left.first.flatMap((a, i) =>
    a !== null || view.right.first[i] !== null ? [i + 1] : []);
  if (exact.evidence === 'different') {
    report.reason = conflict(view, jobs);
    return report;
  }
  const matching = match(view, jobs);
  const { i, j, side, known } = choose(view, matching.flat());
  const t = capture(view[side], i);
  const width = view[side].first.filter(n => n === t).length;
  const common = matching.find(block => block.includes(i)).length;
  report.question = { side, jobs: [i, j], interval: [t - 1, t] };
  report.examples = { matching, alternative: alternate(matching, i, j) };
  report.outcomes = branches(exact, side, known, width, common);
  return report;
}

/** Reconstruct every field locally and accept only the exact canonical bytes. */
export function verifyBuildExplanation(data, left, right, expected) {
  if (arguments.length !== 4) throw new Error('Expected a packet, two series and a trusted context');
  const bytes = _buildBytes(data, 'explanation');
  const result = explainBuild(left, right, expected);
  if (!Buffer.from(encode(result)).equals(bytes)) {
    throw new Error('Build explanation differs from the checked histories');
  }
  return result;
}
