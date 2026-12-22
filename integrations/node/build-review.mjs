/** Independently reconstruct a checks.pass review from two trusted capture series. */
import { createHash } from 'node:crypto';
import { isProxy, isUint8Array } from 'node:util/types';
import {
  _captureEvidence, _checkObservation, _jobNames, encodeChallenge as encode,
} from './challenge.mjs';
import { Journal } from './journal.mjs';
import { analyzeGaps } from './journal-gaps.mjs';

const LIMIT = 1024 * 1024;
const MAX_CAPTURES = 256;
const byteLength = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(Uint8Array.prototype),
  'byteLength').get;

function check(ok, why) {
  if (!ok) throw new Error(why);
}

// Bind a private copy of each parsed input. Count its canonical bytes as we go
// so even repeated references to the same capture consume the per-desk budget.
function snapshot(input, limit) {
  function spend(n) {
    limit -= n;
    check(limit >= 0, 'Build review input too large');
  }
  function scalar(value) {
    check(typeof value !== 'string' || value.length <= limit, 'String too long');
    spend(Buffer.byteLength(encode(value)));
    return value;
  }
  function copy(value, depth) {
    if (value === null || typeof value !== 'object') return scalar(value);
    check(depth <= 3 && !isProxy(value), 'Expected plain capture data');
    const array = Array.isArray(value);
    const proto = Object.getPrototypeOf(value);
    check(array ? proto === Array.prototype : proto === null || proto === Object.prototype,
      'Expected a plain JSON object or array');
    const keys = Reflect.ownKeys(value);
    const size = array ? value.length : keys.length;
    check(array ? size <= MAX_CAPTURES && keys.length === size + 1 : size <= 16,
      'Unexpected build review input shape');
    spend(2 + Math.max(0, size - 1)); // Brackets and separators.
    const result = array ? [] : Object.create(null);
    for (let i = 0; i < size; i++) {
      const key = array ? i : keys[i];
      const field = Object.getOwnPropertyDescriptor(value, key);
      check(field?.enumerable && Object.hasOwn(field, 'value'), 'Expected own data fields');
      if (!array) {
        check(typeof key === 'string', 'Expected string keys');
        scalar(key);
        spend(1); // Colon.
      }
      result[key] = copy(field.value, depth + 1);
    }
    return result;
  }
  return copy(input, 0);
}

function desk(input, side, mode) {
  check(mode === 'commits' || mode === 'snapshots', 'Expected commits or snapshots');
  const samples = snapshot(input, 8 * LIMIT);
  check(Array.isArray(samples) && samples.length >= 2, 'Expected 2 to 256 captures');
  const fingerprints = [], boundaries = [], publications = [];
  let last;
  for (const [index, sample] of samples.entries()) {
    _checkObservation(side, last, sample);
    check(Object.values(sample.jobs).every(row => row.id !== null), 'Missing required job');
    check(!last || sample.attempt === last.attempt, 'Mixed attempts');
    fingerprints.push(sample.fingerprint);
    // Every observation is pinned. Only a newly decisive job adds a journal
    // event, even when the run status or a job phase has changed.
    const events = Object.keys(sample.receipt.facts)
      .filter(id => !last || !Object.hasOwn(last.receipt.facts, id));
    check(last || !events.length, 'The opening already contains decisive evidence');
    if (events.length) {
      publications.push(index + 1);
      boundaries.push({ kind: mode === 'commits' ? 'commit' : 'gap', events });
    }
    last = sample;
  }
  const journal = new Journal({ receiver: side, ..._captureEvidence(last), boundaries });
  check(journal.snapshot === last.snapshot && journal.policyId === last.receipt.policy,
    'Inconsistent closing journal');
  const names = _jobNames(last);
  const positions = state => names.flatMap((name, i) => last.jobs[name].state === state ? [i + 1] : []);
  // A repeated poll or phase change still occupies a capture position.
  const first = names.map(name => {
    const i = samples.findIndex(sample => sample.jobs[name].state !== 'unknown');
    return i < 0 ? null : i + 1;
  });
  return {
    journal, last, first, binding: { mode, fingerprints },
    summary: {
      mode, samples: samples.length, publications, run_status: last.run_status,
      run_conclusion: last.run_conclusion, unresolved: positions('unknown'), blockers: positions('refuted'),
    },
  };
}

function prepare(left, right, leftMode, rightMode) {
  const a = desk(left, 'left', leftMode), b = desk(right, 'right', rightMode);
  const x = a.last, y = b.last;
  for (const key of ['repository', 'workflow_id', 'run_id', 'attempt', 'sha']) {
    check(x[key] === y[key], 'Different build identity');
  }
  const required = _jobNames(x);
  check(encode(required) === encode(_jobNames(y)), 'Different job selections');
  // Neither desk's last sample must precede the other. Compare only facts
  // that one attempt cannot change, regardless of relative collection time.
  check(x.run_status !== 'completed' || y.run_status !== 'completed' ||
    x.run_conclusion === y.run_conclusion, 'Incompatible run conclusions');
  const changed = [];
  for (const [i, name] of required.entries()) {
    const p = x.jobs[name], q = y.jobs[name];
    check(p.id === q.id, 'Different job IDs');
    check(p.status !== 'completed' || q.status !== 'completed' ||
      p.conclusion === q.conclusion, 'Incompatible job conclusions');
    if (encode(p) !== encode(q)) changed.push(i + 1);
  }
  const { repository, workflow_id, run_id, attempt, sha } = x;
  const context = {
    format: 'premisewire/build-context/1', repository, workflow_id, run_id, attempt, sha, required,
    left: a.binding, right: b.binding,
  };
  check(Buffer.byteLength(encode(context)) <= LIMIT, 'Build context too large');
  return { a, b, changed, context };
}

// Place each new, distinct job in one of k existing saves or insert its own
// save in one of k slots among k - 1 saves. Keep counts indexed by final k.
function partitions(size) {
  const ways = [1n];
  for (let n = 1; n <= size; n++) {
    for (let k = n; k >= 1; k--) ways[k] = BigInt(k) * ((ways[k] ?? 0n) + ways[k - 1]);
    ways[0] = 0n;
  }
  return ways.reduce((sum, n) => sum + n);
}

function schedules(groups) {
  return groups.reduce((count, g) => g.kind === 'gap' ? count * partitions(g.events.length) : count, 1n);
}

// Both first groups must contain the first common segment. At least one
// group must end there. A larger group can continue only if it was a gap.
function intersection(a, b) {
  const queue = groups => groups.map(g => ({ kind: g.kind, ids: new Set(g.events) }));
  const x = queue(a), y = queue(b);
  let count = 1n;
  while (x.length && y.length) {
    const common = [...x[0].ids].filter(id => y[0].ids.has(id));
    if (common.length !== Math.min(x[0].ids.size, y[0].ids.size)) return 0n;
    if (x[0].kind === 'gap' && y[0].kind === 'gap') count *= partitions(common.length);
    for (const pending of [x, y]) {
      const group = pending[0];
      for (const id of common) group.ids.delete(id);
      if (!group.ids.size) pending.shift();
      else if (group.kind === 'commit') return 0n;
    }
  }
  return x.length || y.length ? 0n : count;
}

export function _buildEvidence(left, right, shared) {
  return !shared ? 'different' : left === 1 && right === 1 ? 'same' : 'uncertain';
}

function exact(a, b) {
  // Each writer has one immutable outcome. Once checks.pass becomes
  // supported or refuted, it can never change within this attempt.
  const verdict = a.last.status === b.last.status ? 'same' : 'different';
  const x = a.journal.boundaries, y = b.journal.boundaries;
  const [left, right, shared] = [schedules(x), schedules(y), intersection(x, y)].map(Number);
  check([left, right, shared].every(Number.isSafeInteger), 'Unsafe build history count');
  const evidence = _buildEvidence(left, right, shared);
  return { verdict, evidence, left, right, shared };
}

/** Only a trusted collector can establish which histories and publication modes to use. */
export function pinBuild(left, right, options = {}) {
  check(arguments.length >= 2 && arguments.length <= 3, 'Expected two series and optional modes');
  const modes = snapshot(options, LIMIT);
  check(modes && typeof modes === 'object' && !Array.isArray(modes) &&
    Object.keys(modes).every(key => key === 'left_mode' || key === 'right_mode'),
    'Unexpected build options');
  const { left_mode = 'snapshots', right_mode = 'snapshots' } = modes;
  return prepare(left, right, left_mode, right_mode).context;
}

// The explanation uses the same count recurrence, including at width 16.
export { partitions as _buildPartitions };
export { snapshot as _buildSnapshot };

function checked(left, right, expected) {
  const host = snapshot(expected, LIMIT);
  const { a, b, changed, context } = prepare(left, right, host?.left?.mode, host?.right?.mode);
  const text = encode(context);
  check(text === encode(host), 'Build series do not match trusted context');
  return {
    a, b, changed, context: createHash('sha256').update(text).digest('hex'), exact: exact(a, b),
  };
}

// Share only positions from the validated copies and the checked result.
// The explanation never re-reads the caller's captures or context.
export function _buildPositions(left, right, expected) {
  const { a, b, context, exact } = checked(left, right, expected);
  const project = desk => ({ mode: desk.binding.mode, first: desk.first });
  return { left: project(a), right: project(b), context, exact };
}

/** Replay two ordered series against an independently supplied context. */
export function reviewBuild(left, right, expected) {
  check(arguments.length === 3, 'Expected two series and a trusted context');
  const { a, b, changed, context, exact } = checked(left, right, expected);
  return {
    format: 'premisewire/build-review/1', context,
    left: a.summary, right: b.summary, changed, exact,
    analysis: analyzeGaps(a.journal, b.journal, 'checks.pass',
      { left_target: a.journal.pin, right_target: b.journal.pin }),
  };
}

export function _buildBytes(data, label) {
  const size = isUint8Array(data) ? byteLength.call(data) : 0;
  check(size && size <= LIMIT, 'Expected a build ' + label + ' of at most 1 MiB');
  const bytes = Buffer.alloc(size);
  bytes.set(data);
  return bytes;
}

/** Return only the recomputed result, after checking the exact message bytes. */
export function verifyBuildReview(data, left, right, expected) {
  check(arguments.length === 4, 'Expected a packet, two series and a trusted context');
  const bytes = _buildBytes(data, 'review');
  const result = reviewBuild(left, right, expected);
  check(Buffer.from(encode(result)).equals(bytes), 'Build review differs from the checked histories');
  return result;
}
