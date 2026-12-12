/** Offline verification of a CI change against two independently pinned captures. */
import { createHash } from 'node:crypto';

const MAX_BYTES = 8 * 1024 * 1024;
const PHASE = new Map([
  ['requested', 0], ['pending', 0], ['waiting', 0], ['queued', 0],
  ['in_progress', 1], ['completed', 2],
]);

// UTF-8 sorts Unicode scalar values in code point order. Serializing the
// members directly also avoids JS reordering job names such as "10" and "2".
function compare(a, b) {
  return Buffer.compare(Buffer.from(a), Buffer.from(b));
}

function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value !== null && typeof value === 'object') {
    const fields = Object.keys(value).sort(compare).map(k => canonical(k) + ':' + canonical(value[k]));
    return '{' + fields.join(',') + '}';
  }
  if (typeof value === 'number' && !Number.isSafeInteger(value)) throw new Error('Invalid number');
  if (typeof value === 'string' && !value.isWellFormed()) throw new Error('Invalid Unicode');
  return JSON.stringify(value);
}

function state(job) {
  if (job.status !== 'completed') return 'unknown';
  if (job.conclusion === 'success') return 'supported';
  if (['failure', 'timed_out'].includes(job.conclusion)) return 'refuted';
  return 'unknown';
}

function validate(capture, pin) {
  const { fingerprint, ...body } = capture;
  if (capture.format !== 'premisewire/github-checks/1' || fingerprint !== pin ||
      pin !== createHash('sha256').update(canonical(body)).digest('hex')) {
    throw new Error('Capture does not match its pin');
  }
  const names = Object.keys(capture.jobs).sort(compare);
  if (!names.length || names.length > 16) throw new Error('Expected 1–16 selected jobs');
  const states = names.map(name => {
    const job = capture.jobs[name];
    const actual = state(job);
    if (actual !== job.state) throw new Error('Incorrect job state');
    return actual;
  });
  const verdict = states.includes('refuted') ? 'refuted' :
    states.includes('unknown') ? 'unknown' : 'supported';
  if (verdict !== capture.status || verdict !== capture.receipt.status) {
    throw new Error('Incorrect checks.pass verdict');
  }
  return names;
}

function relation(before, after, names) {
  for (const field of ['repository', 'workflow_id', 'run_id', 'sha']) {
    if (before[field] !== after[field]) throw new Error('Different ' + field);
  }
  if (before.attempt > after.attempt) throw new Error('Reversed attempts');
  if (before.attempt < after.attempt) {
    const ids = new Set(names.map(name => before.jobs[name].id).filter(id => id !== null));
    if (names.some(name => ids.has(after.jobs[name].id))) throw new Error('Reused job ID');
    return 'rerun';
  }
  if (before.fingerprint === after.fingerprint) return 'replay';
  if (before.run_status === 'completed' ||
      PHASE.get(after.run_status) < PHASE.get(before.run_status)) {
    throw new Error('Invalid progression of the run');
  }
  for (const name of names) {
    const a = before.jobs[name], b = after.jobs[name];
    if (a.status === 'missing') continue;
    if (a.id !== b.id || PHASE.get(b.status) < PHASE.get(a.status) ||
        (a.status === 'completed' && canonical(a) !== canonical(b))) {
      throw new Error('Inconsistent observations of one job');
    }
  }
  return 'update';
}

function explanation(before, after, names) {
  const changed = names.filter(name => before.jobs[name].state !== after.jobs[name].state);
  const failed = names.filter(name => before.jobs[name].state === 'refuted');
  let fixed = [], alternatives = [];
  if (before.status !== after.status) {
    if (after.status === 'supported') {
      fixed = changed; // Every missing pass must be supplied.
    } else if (after.status === 'refuted') {
      alternatives = names.filter(name => after.jobs[name].state === 'refuted');
    } else {
      // To reach unknown, remove all previous failures. A preexisting unknown
      // can remain. Otherwise one new unknown must also be introduced.
      fixed = failed;
      if (!names.some(name => before.jobs[name].state === 'unknown') &&
          !failed.some(name => after.jobs[name].state === 'unknown')) {
        alternatives = names.filter(name => after.jobs[name].state === 'unknown');
      }
    }
  }
  // Tied groups share all fixed members. Select eight by input atom order
  // before translating to job names, then present those groups in name order.
  const atom = name => 'check.' + (names.indexOf(name) + 1) + '.pass';
  alternatives.sort((a, b) => compare(atom(a), atom(b)));
  const sets = alternatives.length ?
    alternatives.slice(0, 8).sort(compare).map(name => [...fixed, name].sort(compare)) :
    fixed.length ? [fixed] : [];
  const total = alternatives.length || sets.length;
  return { changed, sets, minimum: true, total, truncated: total > sets.length };
}

/** Supply trusted Python capture fingerprints in earlier, later order. */
export function verifyChange(wire, expectedBefore, expectedAfter) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) ||
      Buffer.byteLength(wire) > MAX_BYTES) throw new TypeError('Expected up to 8 MiB of UTF-8 JSON');
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const { before, after } = JSON.parse(text);
  const names = validate(before, expectedBefore);
  if (canonical(names) !== canonical(validate(after, expectedAfter))) {
    throw new Error('Different required jobs');
  }
  const result = {
    format: 'premisewire/github-change/1',
    kind: relation(before, after, names),
    before,
    after,
    receipt_current: canonical(before.receipt) === canonical(after.receipt),
    verdict_changed: before.status !== after.status,
    revisit: names.filter(name => canonical(before.jobs[name]) !== canonical(after.jobs[name])),
    unresolved: names.filter(name => after.jobs[name].state === 'unknown'),
    blockers: names.filter(name => after.jobs[name].state === 'refuted'),
    explanation: explanation(before, after, names),
  };
  // Comparing to the original bytes also excludes duplicate keys, extra
  // fields, altered array order, and noncanonical encodings.
  if (canonical(result) !== text) throw new Error('Expected the canonical recomputed change');
  return result;
}
