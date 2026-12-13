/** Resolve selected claims from a pinned GitHub capture and a separately pinned seal. */
import { createHash } from 'node:crypto';

const REQUEST = 'premisewire/challenge/1';
const WITNESS = 'premisewire/witness/1';
const LIMIT = 16 * 1024;
const PHASE = new Map([
  ['requested', 0], ['pending', 0], ['waiting', 0], ['queued', 0],
  ['in_progress', 1], ['completed', 2],
]);

function check(ok, message) {
  if (!ok) throw new Error(message);
}

// UTF-8 order agrees with scalar order. Construct object members directly so
// JavaScript cannot move integer-like job names ahead of other keys.
function keys(obj) {
  check(obj !== null && typeof obj === 'object' && !Array.isArray(obj), 'Expected an object');
  return Object.keys(obj).sort((a, b) => Buffer.compare(Buffer.from(a), Buffer.from(b)));
}

export function encodeChallenge(value) {
  if (Array.isArray(value)) return '[' + Array.from(value, encodeChallenge).join(',') + ']';
  if (value !== null && typeof value === 'object') {
    return '{' + keys(value).map(k => encodeChallenge(k) + ':' + encodeChallenge(value[k])).join(',') + '}';
  }
  check(value === null || typeof value === 'boolean' || Number.isSafeInteger(value) ||
    (typeof value === 'string' && value.isWellFormed()), 'Invalid JSON scalar');
  return JSON.stringify(value);
}

function hash(value) {
  return createHash('sha256').update(encodeChallenge(value)).digest('hex');
}

function fields(obj, expected) {
  const names = keys(obj);
  check(names.length === expected.length && expected.every(k => Object.hasOwn(obj, k)),
    'Unexpected or missing fields');
}

function read(wire) {
  check((typeof wire === 'string' || wire instanceof Uint8Array) && Buffer.byteLength(wire) <= LIMIT,
    'Expected up to 16 KiB of UTF-8 JSON');
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const value = JSON.parse(text);
  keys(value);
  // Exact re-encoding also rejects duplicate keys and alternate number spellings.
  check(encodeChallenge(value) === text, 'Expected canonical JSON');
  return value;
}

const digest = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const positive = value => Number.isSafeInteger(value) && value > 0;
const failed = row => row[2] === 'failure' || row[2] === 'timed_out';
const decisive = row => failed(row) || row[2] === 'success';

function verdict(rows) {
  if (rows.some(failed)) return 'refuted';
  return rows.every(decisive) ? 'supported' : 'unknown';
}

function validatePhase(status, conclusion) {
  check(PHASE.has(status) && (status === 'completed' ?
    typeof conclusion === 'string' && /^[a-z][a-z0-9_]{0,63}$/.test(conclusion) :
    conclusion === null), 'Invalid CI phase or conclusion');
}

function validateRow(row) {
  check(Array.isArray(row) && row.length === 3, 'Expected a job triple');
  const [id, status, conclusion] = row;
  if (status === 'missing') {
    check(id === null && conclusion === null, 'Malformed missing job');
  } else {
    check(positive(id), 'Invalid job ID');
    validatePhase(status, conclusion);
  }
}

// Rebuild the fixed checks.pass policy and its one observation per decisive job.
function validateReceipt(capture, names, rows) {
  const scope = hash([capture.run_id, capture.attempt, names]).slice(0, 20);
  const session = 'gh.' + capture.sha + '.' + scope;
  const atoms = names.map((_, i) => 'check.' + (i + 1) + '.pass');
  const sources = Object.fromEntries(atoms.map((atom, i) => ['job' + (i + 1), [atom]]));
  const rules = atoms.map((atom, i) => ['failed_' + (i + 1), '!checks.pass', ['!' + atom]]);
  rules.sort((a, b) => a[0] < b[0] ? -1 : 1);
  rules.unshift(['all_pass', 'checks.pass', atoms.sort()]);
  const policy = hash(['premisewire/1', session, sources, rules]);
  const facts = {}, cursor = {};
  rows.forEach((row, i) => {
    if (!decisive(row)) return;
    const agent = 'job' + (i + 1);
    const value = (failed(row) ? '!' : '') + sources[agent][0];
    const evidence = names[i] + ' | run ' + capture.run_id + ' attempt ' + capture.attempt +
      ' job ' + row[0] + ' | ' + row[2];
    facts[agent + ':1'] = hash([agent + ':1', value, evidence]);
    const event = { agent, evidence, kind: 'assert', prev: policy, seq: 1, value };
    cursor[agent] = [1, hash(event)];
  });
  const status = verdict(rows);
  const receipt = { facts, format: 'premisewire/receipt/1', goal: 'checks.pass', policy, status };
  check(status === capture.status && capture.snapshot === hash([policy, cursor]) &&
    encodeChallenge(capture.receipt) === encodeChallenge(receipt), 'Inconsistent CI receipt');
}

function validate(capture) {
  fields(capture, ['attempt', 'fingerprint', 'format', 'jobs', 'receipt', 'repository',
    'run_conclusion', 'run_id', 'run_status', 'sha', 'snapshot', 'status', 'workflow_id']);
  const { fingerprint, ...body } = capture;
  check(body.format === 'premisewire/github-checks/1' && fingerprint === hash(body),
    'Incorrect capture fingerprint');
  check([body.run_id, body.workflow_id, body.attempt].every(positive) &&
    typeof body.sha === 'string' && /^[0-9a-f]{40}$/.test(body.sha) &&
    typeof body.repository === 'string' && /^[A-Za-z0-9-]+\/(?!\.{1,2}$)[A-Za-z0-9_.-]+$/.test(body.repository),
    'Invalid capture identity');
  validatePhase(body.run_status, body.run_conclusion);
  const names = keys(body.jobs);
  const ids = new Set();
  check(names.length && names.length <= 16, 'Expected 1–16 selected jobs');
  const rows = names.map(name => {
    check(name.trim() && [...name].length <= 160 && !/[\p{C}\p{Z}]/u.test(name.replaceAll(' ', '')),
      'Expected a printable job name');
    const job = body.jobs[name];
    fields(job, ['id', 'status', 'conclusion', 'state']);
    const row = [job.id, job.status, job.conclusion];
    validateRow(row);
    if (job.id !== null) {
      check(!ids.has(job.id), 'Duplicate job ID');
      ids.add(job.id);
      check(body.run_status !== 'completed' || job.status === 'completed', 'Unfinished job');
    }
    check(job.state === verdict([row]), 'Incorrect job state');
    return row;
  });
  validateReceipt(capture, names, rows);
  return { names, rows };
}

function validateCase(caseId) {
  check(typeof caseId === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(caseId), 'Invalid case ID');
}

function validateClaim(caseId, claim) {
  validateCase(caseId);
  const scope = keys(claim);
  check(scope.length && scope.every(k => k === 'status' ?
    ['supported', 'refuted', 'unknown'].includes(claim.status) :
    k === 'receipt_current' && typeof claim.receipt_current === 'boolean'), 'Invalid claim');
  return Object.fromEntries(scope.map(k => [k, claim[k]]));
}

function seal(before, caseId, scope, ask, witness) {
  return hash(['premisewire/challenge-seal/1', caseId, before.fingerprint,
    hash(before.receipt), witness.after, witness.attempt, witness.changed, scope,
    ask, witness.rows]);
}

const changedAt = (mask, i) => Boolean(mask & (1 << i));
const different = (a, b) => a.some((value, i) => value !== b[i]);

// Apply only the disclosed changes. Null slots are withheld observations,
// distinct from an actual missing job whose triple is [null, 'missing', null].
function reveal(before, old, ask, witness) {
  const { after, attempt, changed, rows } = witness;
  check(digest(after) && positive(attempt) && attempt >= before.attempt &&
    Number.isInteger(changed) && changed >= 0 && changed < (1 << old.length), 'Invalid change header');
  const rerun = attempt !== before.attempt;
  if (after === before.fingerprint) check(!rerun && !changed, 'Invalid replay');
  else check(rerun || before.run_status !== 'completed', 'Changed a completed run');
  check(Array.isArray(ask) && Array.isArray(rows) && ask.length === rows.length &&
    ask.every((i, j) => Number.isInteger(i) && i >= 0 && i < old.length &&
      (!j || ask[j - 1] < i) && changedAt(changed, i)), 'Invalid selection');
  const prior = new Set(old.map(row => row[0]));
  const visible = new Set();
  let next = 0;
  return old.map((job, i) => {
    if (!changedAt(changed, i)) {
      check(!rerun || job[0] === null, 'Unchanged job across attempts');
      return job;
    }
    check(rerun || job[1] !== 'completed', 'Changed a completed job');
    if (ask[next] !== i) return null;
    const row = rows[next++];
    validateRow(row);
    check(different(job, row), 'Expected a changed observation');
    if (!rerun && job[0] !== null) {
      check(row[0] === job[0] && PHASE.get(row[1]) >= PHASE.get(job[1]), 'Job regressed');
    } else {
      check(row[0] === null || !prior.has(row[0]), 'Reused job ID');
    }
    if (row[0] !== null) {
      check(!visible.has(row[0]), 'Duplicate disclosed job');
      visible.add(row[0]);
    }
    return row;
  });
}

function select(old, rows, rerun, scope) {
  const changed = rows.map((_, i) => i).filter(i => different(old[i], rows[i]));
  const mask = changed.reduce((bits, i) => bits | (1 << i), 0);
  let ask = [];
  if (scope.includes('status') && !old.some((r, i) => !changedAt(mask, i) && failed(r))) {
    const blocker = changed.find(i => failed(rows[i]));
    ask = blocker === undefined ? changed : [blocker];
  }
  // Any prior status question already covers all changes or reveals a failure.
  if (scope.includes('receipt_current') && !rerun && !ask.length) {
    const signal = changed.find(i => decisive(rows[i]));
    ask = signal === undefined ? changed : [signal];
  }
  return { ask, changed, mask };
}

function prepare(before, after, caseId, scope) {
  const old = validate(before), current = validate(after);
  for (const field of ['repository', 'workflow_id', 'run_id', 'sha']) {
    check(before[field] === after[field], 'Different ' + field);
  }
  check(encodeChallenge(old.names) === encodeChallenge(current.names), 'Different required jobs');
  const rerun = after.attempt !== before.attempt;
  check(rerun || PHASE.get(after.run_status) >= PHASE.get(before.run_status), 'Run regressed');
  const { ask, mask, changed } = select(old.rows, current.rows, rerun, scope);
  const header = { after: after.fingerprint, attempt: after.attempt, changed: mask };
  const packet = indices => ({ ...header, rows: indices.map(i => current.rows[i]) });
  reveal(before, old.rows, changed, packet(changed));
  const witness = packet(ask);
  return { ask, witness, pin: seal(before, caseId, scope, ask, witness) };
}

/** Compute the independent pin without seeing the disputed values. */
export function challengeSeal(before, after, caseId, fields = ['status', 'receipt_current']) {
  validateCase(caseId);
  check(Array.isArray(fields) && fields.length && new Set(fields).size === fields.length &&
    fields.every(k => k === 'status' || k === 'receipt_current'), 'Invalid challenge fields');
  return prepare(before, after, caseId, [...fields].sort()).pin;
}

export function planChallenge(before, after, caseId, proposed) {
  const claim = validateClaim(caseId, proposed);
  const { ask, pin } = prepare(before, after, caseId, keys(claim));
  return { ask, case: caseId, claim, format: REQUEST, seal: pin };
}

export function answerChallenge(before, after, requestWire) {
  const request = read(requestWire);
  fields(request, ['ask', 'case', 'claim', 'format', 'seal']);
  const claim = validateClaim(request.case, request.claim);
  const { ask, pin, witness } = prepare(before, after, request.case, keys(claim));
  check(request.format === REQUEST && request.seal === pin &&
    encodeChallenge(request.ask) === encodeChallenge(ask), 'Request differs from the plan');
  const { after: later, attempt, changed, rows } = witness;
  return { after: later, attempt, changed, format: WITNESS, request: hash(request), rows };
}

// No negative inference from omission. A failure settles status, and a new
// decisive observation or a new attempt is sufficient to expire a receipt.
function infer(scope, rows, mask, rerun) {
  const visible = rows.filter(row => row !== null);
  const complete = visible.length === rows.length;
  const answer = {};
  if (scope.includes('receipt_current')) {
    const expired = rerun ||
      rows.some((row, i) => row !== null && changedAt(mask, i) && decisive(row));
    if (!expired && !complete) return null;
    answer.receipt_current = !expired;
  }
  if (scope.includes('status')) {
    if (!complete && !visible.some(failed)) return null;
    answer.status = verdict(visible);
  }
  return answer;
}

/** latest is a trusted current capture fingerprint, or null for an unavailable source. */
export function verifyChallenge(before, requestWire, replyWire, { caseId, claim, expected, latest }) {
  const request = read(requestWire), witness = read(replyWire);
  const old = validate(before).rows;
  fields(request, ['ask', 'case', 'claim', 'format', 'seal']);
  fields(witness, ['after', 'attempt', 'changed', 'format', 'request', 'rows']);
  const proposed = validateClaim(caseId, claim);
  check(digest(expected) && expected === request.seal && request.case === caseId &&
    request.format === REQUEST && encodeChallenge(request.claim) === encodeChallenge(proposed),
    'Incorrect target, claim or expected seal');
  const scope = keys(proposed);
  check(witness.format === WITNESS && witness.request === hash(request) &&
    seal(before, caseId, scope, request.ask, witness) === expected,
    'Witness does not match the sealed request');
  check(latest === null || digest(latest), 'Expected the latest fingerprint or null');
  const rows = reveal(before, old, request.ask, witness);
  const resolve = data => infer(scope, data, witness.changed, witness.attempt !== before.attempt);
  const answer = resolve(rows);
  check(answer, 'Insufficient evidence');
  for (const i of request.ask) {
    check(resolve(rows.with(i, null)) === null, 'Redundant observation');
  }
  const current = latest === witness.after;
  const differences = current ? scope.filter(k => answer[k] !== proposed[k]) : [];
  const outcome = latest === null ? 'unavailable' : !current ? 'superseded' :
    differences.length ? 'correct' : 'agree';
  return { answer: current ? answer : null, case: caseId, differences,
    format: 'premisewire/resolution/1', outcome, request: witness.request };
}

// Binary envelopes preserve the canonical JSON commitments. Neither codec
// checks a trusted seal or answers a claim. Use verifyChallenge for that.
const STATUSES = [null, 'supported', 'refuted', 'unknown'];
const WAITING = [null, 'requested', 'pending', 'waiting', 'queued', 'in_progress'];
const FINAL = ['success', 'failure', 'timed_out'];

function indices(mask) {
  return Array.from({ length: 16 }, (_, i) => i).filter(i => changedAt(mask, i));
}

function packRow(row) {
  validateRow(row);
  const [id, state, outcome] = row;
  if (state === 'missing') return Buffer.of(0);
  const extra = outcome !== null && !FINAL.includes(outcome) ? outcome : '';
  const data = Buffer.alloc(9 + extra.length);
  data[0] = extra ? 8 + extra.length :
    state === 'completed' ? 6 + FINAL.indexOf(outcome) : WAITING.indexOf(state);
  data.writeBigUInt64BE(BigInt(id), 1);
  data.write(extra, 9, 'ascii');
  return data;
}

/** Pack one structured request or witness, without changing any hashes. */
export function packChallenge(record) {
  if (record.format === REQUEST) {
    fields(record, ['ask', 'case', 'claim', 'format', 'seal']);
    const claim = validateClaim(record.case, record.claim);
    check(digest(record.seal) && Array.isArray(record.ask) && record.ask.length <= 16,
      'Invalid challenge header');
    let mask = 0, prev = -1;
    for (const index of record.ask) {
      check(Number.isInteger(index) && index > prev && index < 16, 'Invalid job order');
      mask |= 1 << index;
      prev = index;
    }
    const data = Buffer.alloc(39 + record.case.length);
    data.write('PWQ1');
    data.write(record.seal, 4, 'hex');
    data.writeUInt16BE(mask, 36);
    data[38] = STATUSES.indexOf(claim.status ?? null) |
      (Object.hasOwn(claim, 'receipt_current') ? (claim.receipt_current ? 4 : 8) : 0);
    data.write(record.case, 39, 'ascii');
    return data;
  }
  fields(record, ['after', 'attempt', 'changed', 'format', 'request', 'rows']);
  const { after, attempt, changed, format, request, rows } = record;
  check(format === WITNESS && digest(after) && digest(request) && positive(attempt) &&
    Number.isInteger(changed) && changed >= 0 && changed <= 65535 &&
    Array.isArray(rows) && rows.length <= indices(changed).length, 'Invalid witness header');
  const data = Buffer.alloc(79);
  data.write('PWW1');
  data.write(request, 4, 'hex');
  data.write(after, 36, 'hex');
  data.writeBigUInt64BE(BigInt(attempt), 68);
  data.writeUInt16BE(changed, 76);
  data[78] = rows.length;
  return Buffer.concat([data, ...Array.from(rows, packRow)]);
}

function unpackRows(data) {
  const rows = [];
  let offset = 79;
  check(data.length >= offset && data[78] <= 16, 'Invalid witness length or count');
  while (rows.length < data[78]) {
    const tag = data.readUInt8(offset++);
    check(tag <= 72, 'Invalid witness tag');
    if (tag === 0) {
      rows.push([null, 'missing', null]);
      continue;
    }
    const id = Number(data.readBigUInt64BE(offset));
    offset += 8;
    if (tag < 6) rows.push([id, WAITING[tag], null]);
    else if (tag <= 8) rows.push([id, 'completed', FINAL[tag - 6]]);
    else {
      const end = offset + tag - 8;
      rows.push([id, 'completed', data.toString('latin1', offset, end)]);
      offset = end;
    }
  }
  check(offset === data.length, 'Truncated or trailing witness bytes');
  return rows;
}

/** Decode exactly one shortest-form PWQ1 or PWW1 message. */
export function unpackChallenge(bytes) {
  check(bytes instanceof Uint8Array && bytes.byteLength <= LIMIT, 'Expected up to 16 KiB of bytes');
  const data = Buffer.from(bytes);
  const magic = data.toString('latin1', 0, 4);
  let packet;
  if (magic === 'PWQ1') {
    check(data.length >= 40 && data.length <= 87, 'Invalid request length');
    const flags = data[38], claim = {};
    if (flags & 12) claim.receipt_current = Boolean(flags & 4);
    if (flags & 3) claim.status = STATUSES[flags & 3];
    packet = { ask: indices(data.readUInt16BE(36)), case: data.toString('latin1', 39),
      claim, format: REQUEST, seal: data.toString('hex', 4, 36) };
  } else {
    check(magic === 'PWW1', 'Unknown binary challenge format');
    const rows = unpackRows(data);
    packet = { after: data.toString('hex', 36, 68), attempt: Number(data.readBigUInt64BE(68)),
      changed: data.readUInt16BE(76), format: WITNESS, request: data.toString('hex', 4, 36), rows };
  }
  // Repacking enforces safe integers, ASCII syntax, valid flags and the
  // dedicated short forms for the three decisive outcomes.
  check(packChallenge(packet).equals(data), 'Expected a canonical binary challenge');
  return packet;
}
