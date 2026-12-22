/** Resolve selected claims from a pinned GitHub capture and a separately pinned seal. */
import { createHash } from 'node:crypto';

const REQUEST = 'premisewire/challenge/1';
const WITNESS = 'premisewire/witness/1';
const REFRESH = 'premisewire/refresh/1';
const REFRESH_HEADER = 82;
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

// The journal and the receipt must use identical policy and evidence text.
function deriveEvidence(capture, names, rows) {
  const scope = hash([capture.run_id, capture.attempt, names]).slice(0, 20);
  const session = 'gh.' + capture.sha + '.' + scope;
  const atoms = names.map((_, i) => 'check.' + (i + 1) + '.pass');
  const sources = Object.fromEntries(atoms.map((atom, i) => ['job' + (i + 1), [atom]]));
  const rules = atoms.map((atom, i) => ['failed_' + (i + 1), '!checks.pass', ['!' + atom]]);
  rules.sort((a, b) => a[0] < b[0] ? -1 : 1);
  rules.unshift(['all_pass', 'checks.pass', atoms.sort()]);
  const policy = hash(['premisewire/1', session, sources, rules]);
  const events = [];
  rows.forEach((row, i) => {
    if (!decisive(row)) return;
    const agent = 'job' + (i + 1);
    const value = (failed(row) ? '!' : '') + sources[agent][0];
    const evidence = names[i] + ' | run ' + capture.run_id + ' attempt ' + capture.attempt +
      ' job ' + row[0] + ' | ' + row[2];
    events.push({ agent, evidence, kind: 'assert', prev: policy, seq: 1, value });
  });
  return { session, sources, rules, policy, events };
}

/** Rebuild a journal's inputs from a capture already checked by _checkObservation. */
export function _captureEvidence(capture) {
  const names = _jobNames(capture);
  const { session, sources, rules, events } = deriveEvidence(capture, names, _jobRows(capture, names));
  return {
    policy: { name: session, sources, rules: rules.map(([id, head, body]) => ({ id, head, body })) },
    events,
  };
}

function deriveReceipt(capture, names, rows) {
  const { policy, events } = deriveEvidence(capture, names, rows);
  const facts = {}, cursor = {};
  for (const event of events) {
    const { agent, value, evidence } = event;
    facts[agent + ':1'] = hash([agent + ':1', value, evidence]);
    cursor[agent] = [1, hash(event)];
  }
  const status = verdict(rows);
  const receipt = { facts, format: 'premisewire/receipt/1', goal: 'checks.pass', policy, status };
  return { status, snapshot: hash([policy, cursor]), receipt };
}

/** Job indices in a run patch use the same scalar ordering as the receipt. */
export function _jobNames(capture) {
  return keys(capture.jobs);
}

export function _jobRows(capture, names = _jobNames(capture)) {
  return names.map(name => {
    const { id, status, conclusion } = capture.jobs[name];
    return [id, status, conclusion];
  });
}

/** Rebuild a candidate capture. The observer still checks the entire history and trusted digest. */
export function _captureFromRows(previous, { attempt, status, conclusion }, rows) {
  check(positive(attempt), 'Expected a positive attempt');
  validatePhase(status, conclusion);
  const names = _jobNames(previous);
  check(rows.length === names.length, 'Expected one row per job');
  const jobs = Object.fromEntries(names.map((name, i) => {
    const row = rows[i];
    validateRow(row);
    return [name, { id: row[0], status: row[1], conclusion: row[2], state: verdict([row]) }];
  }));
  const { format, repository, workflow_id, run_id, sha } = previous;
  const body = { format, repository, workflow_id, run_id, sha, attempt, run_status: status,
    run_conclusion: conclusion, jobs, ...deriveReceipt({ run_id, sha, attempt }, names, rows) };
  return { ...body, fingerprint: hash(body) };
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
  const names = _jobNames(body);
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
  const { status, snapshot, receipt } = deriveReceipt(capture, names, rows);
  check(status === capture.status && snapshot === capture.snapshot &&
    encodeChallenge(capture.receipt) === encodeChallenge(receipt), 'Inconsistent CI receipt');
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

function select(old, rows, rerun, scope, changed, mask) {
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
  return ask;
}

function transition(before, after, old, current) {
  for (const field of ['repository', 'workflow_id', 'run_id', 'sha']) {
    check(before[field] === after[field], 'Different ' + field);
  }
  check(encodeChallenge(old.names) === encodeChallenge(current.names), 'Different required jobs');
  const rerun = after.attempt !== before.attempt;
  check(rerun || PHASE.get(after.run_status) >= PHASE.get(before.run_status), 'Run regressed');
  const changed = old.rows.map((_, i) => i).filter(i => different(old.rows[i], current.rows[i]));
  const mask = changed.reduce((bits, i) => bits | (1 << i), 0);
  const header = { after: after.fingerprint, attempt: after.attempt, changed: mask };
  reveal(before, old.rows, changed, { ...header, rows: changed.map(i => current.rows[i]) });
  return { changed, header, rerun };
}

/** The observer already checked the previous capture in this same traversal. */
export function _checkObservation(caseId, previous, sample) {
  validateCase(caseId);
  const current = validate(sample);
  if (previous) {
    const names = _jobNames(previous);
    transition(previous, sample, { names, rows: _jobRows(previous, names) }, current);
  }
}

function prepare(before, after, caseId, scope, old = validate(before), current = validate(after)) {
  const { changed, header, rerun } = transition(before, after, old, current);
  const ask = select(old.rows, current.rows, rerun, scope, changed, header.changed);
  const witness = { ...header, rows: ask.map(i => current.rows[i]) };
  return { ask, witness, pin: seal(before, caseId, scope, ask, witness) };
}

function checkedScope(caseId, fields) {
  validateCase(caseId);
  check(Array.isArray(fields) && fields.length && new Set(fields).size === fields.length &&
    fields.every(k => k === 'status' || k === 'receipt_current'), 'Invalid challenge fields');
  return [...fields].sort();
}

/** Compute the independent pin without seeing the disputed values. */
export function challengeSeal(before, after, caseId, fields = ['status', 'receipt_current']) {
  return prepare(before, after, caseId, checkedScope(caseId, fields)).pin;
}

export function planChallenge(before, after, caseId, proposed) {
  const claim = validateClaim(caseId, proposed);
  const { ask, pin } = prepare(before, after, caseId, keys(claim));
  return { ask, case: caseId, claim, format: REQUEST, seal: pin };
}

function checkedRequest(wire) {
  const request = read(wire);
  fields(request, ['ask', 'case', 'claim', 'format', 'seal']);
  validateClaim(request.case, request.claim);
  return request;
}

function replyFor(request, { ask, pin, witness }) {
  check(request.format === REQUEST && request.seal === pin &&
    encodeChallenge(request.ask) === encodeChallenge(ask), 'Request differs from the plan');
  const { after, attempt, changed, rows } = witness;
  return { after, attempt, changed, format: WITNESS, request: hash(request), rows };
}

export function answerChallenge(before, after, requestWire) {
  const request = checkedRequest(requestWire);
  return replyFor(request, prepare(before, after, request.case, keys(request.claim)));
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

function verifyRecords(before, old, request, witness, { caseId, claim, expected, latest }) {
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
  const result = { answer: current ? answer : null, case: caseId, differences,
    format: 'premisewire/resolution/1', outcome, request: witness.request };
  return { result, rows };
}

/** latest is a trusted current capture fingerprint, or null for an unavailable source. */
export function verifyChallenge(before, requestWire, replyWire, options) {
  return verifyRecords(before, validate(before).rows, read(requestWire), read(replyWire), options).result;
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

function jobMask(ask) {
  check(Array.isArray(ask) && ask.length <= 16, 'Expected up to 16 job indices');
  let mask = 0, prev = -1;
  for (const index of ask) {
    check(Number.isInteger(index) && index > prev && index < 16, 'Invalid job order');
    mask |= 1 << index;
    prev = index;
  }
  return mask;
}

/** Pack one structured request or witness, without changing any hashes. */
export function packChallenge(record) {
  if (record.format === REQUEST) {
    fields(record, ['ask', 'case', 'claim', 'format', 'seal']);
    const claim = validateClaim(record.case, record.claim);
    check(digest(record.seal), 'Invalid challenge header');
    const mask = jobMask(record.ask);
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

function unpackRows(data, offset, count) {
  const rows = [];
  check(data.length >= offset && count <= 16, 'Invalid witness length or count');
  while (rows.length < count) {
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
    const rows = unpackRows(data, 79, data[78]);
    packet = { after: data.toString('hex', 36, 68), attempt: Number(data.readBigUInt64BE(68)),
      changed: data.readUInt16BE(76), format: WITNESS, request: data.toString('hex', 4, 36), rows };
  }
  // Repacking enforces safe integers, ASCII syntax, valid flags and the
  // dedicated short forms for the three decisive outcomes.
  check(packChallenge(packet).equals(data), 'Expected a canonical binary challenge');
  return packet;
}

// A refresh renews the original A → B question against C. Evidence is
// reusable by job index, but only an independent observer can bind both seals.
function renewalPin(previous, fresh) {
  return hash(['premisewire/refresh-seal/1', previous, fresh]);
}

function prepareRefresh(a, b, c, caseId, scope) {
  const base = validate(a), prior = validate(b), current = validate(c);
  check(c.fingerprint !== a.fingerprint && c.fingerprint !== b.fingerprint,
    'Expected a distinct new capture');
  const old = prepare(a, b, caseId, scope, base, prior);
  transition(b, c, prior, current);
  const fresh = prepare(a, c, caseId, scope, base, current);
  return { old, fresh };
}

export function refreshSeal(a, b, c, caseId, fields = ['receipt_current', 'status']) {
  const { old, fresh } = prepareRefresh(a, b, c, caseId, checkedScope(caseId, fields));
  return renewalPin(old.pin, fresh.pin);
}

export function refreshChallenge(a, b, c, requestWire) {
  const question = checkedRequest(requestWire);
  const { old, fresh } = prepareRefresh(a, b, c, question.case, keys(question.claim));
  const previous = replyFor(question, old);
  const { ask, witness } = fresh;
  const rows = witness.rows.map((row, j) => {
    const prior = previous.rows[question.ask.indexOf(ask[j])];
    return prior && !different(prior, row) ? null : row;
  });
  return { after: witness.after, ask, attempt: witness.attempt, changed: witness.changed,
    format: REFRESH, request: previous.request, rows };
}

function refreshMasks(packet) {
  fields(packet, ['after', 'ask', 'attempt', 'changed', 'format', 'request', 'rows']);
  const { after, ask, attempt, changed, format, request, rows } = packet;
  const selected = jobMask(ask);
  check(format === REFRESH && digest(request) && digest(after) && positive(attempt) &&
    Number.isInteger(changed) && changed >= 0 && changed <= 65535 && !(selected & ~changed) &&
    Array.isArray(rows) && rows.length === ask.length, 'Invalid refresh header');
  let reused = 0;
  for (const [j, row] of rows.entries()) {
    if (row === null) reused |= 1 << ask[j];
    else validateRow(row);
  }
  return { selected, reused };
}

// The receiver can check continuity of disclosed observations and unchanged
// slots. The observer checked the full B → C transition, including hidden jobs.
function checkProgress(base, b, prior, c, current) {
  const same = b.attempt === c.attempt;
  check(c.attempt >= b.attempt && c.after !== b.after, 'Invalid refresh order');
  const owners = new Map();
  prior.forEach((row, i) => {
    if (row && row[0] !== null) owners.set(row[0], i);
  });
  current.forEach((row, i) => {
    if (!row) return;
    const old = prior[i];
    if (same && changedAt(b.changed, i) && !changedAt(c.changed, i)) {
      check(PHASE.get(base[i][1]) === 0, 'Job reverted during an attempt');
    }
    if (same && old && old[0] !== null) {
      check(row[0] === old[0] && PHASE.get(row[1]) >= PHASE.get(old[1]) &&
        (old[1] !== 'completed' || !different(old, row)), 'Inconsistent refreshed job');
    }
    if (owners.has(row[0])) {
      check(same && owners.get(row[0]) === i, 'Reused a prior job ID');
    }
  });
}

/** Verify A → B, reconstruct A → C and recheck the head before publishing. */
export function verifyRefresh(a, requestWire, replyWire, packetWire,
  { caseId, claim, expected, renewal, opened, latest }) {
  const base = validate(a).rows;
  const question = read(requestWire), previous = read(replyWire), packet = read(packetWire);
  const old = verifyRecords(a, base, question, previous,
    { caseId, claim, expected, latest: previous.after });
  const { reused } = refreshMasks(packet);
  check(packet.request === previous.request && packet.after !== a.fingerprint,
    'Refresh differs from the original question or repeats the baseline');
  const { after, ask, attempt, changed } = packet;
  const rows = packet.rows.map((row, j) => {
    const prior = previous.rows[question.ask.indexOf(ask[j])];
    if (row === null) {
      check(prior, 'No prior disclosure for this reuse marker');
      return prior;
    }
    check(!prior || different(prior, row), 'Redundant retransmission');
    return row;
  });
  const scope = keys(question.claim);
  const freshPin = seal(a, caseId, scope, ask, { after, attempt, changed, rows });
  check(renewal === renewalPin(expected, freshPin), 'Incorrect refresh seal');
  const request = { ask, case: caseId, claim: question.claim, format: REQUEST, seal: freshPin };
  const reply = { after, attempt, changed, format: WITNESS, request: hash(request), rows };
  const fresh = verifyRecords(a, base, request, reply, { caseId, claim, expected: freshPin, latest: after });
  checkProgress(base, previous, old.rows, reply, fresh.rows);
  check(opened === null || digest(opened), 'Expected an opening fingerprint or null');
  const closing = typeof latest === 'function' ? latest() : latest;
  check(closing === null || digest(closing), 'Expected a closing fingerprint or null');
  const current = opened === after && closing === after;
  const { answer, differences, outcome } = fresh.result;
  const withheld = opened === null || closing === null ? 'unavailable' : 'superseded';
  return { after, answer: current ? answer : null, case: caseId,
    changed_fields: current ? scope.filter(k => old.result.answer[k] !== answer[k]) : [],
    differences: current ? differences : [], exchange: current ? { reply, request } : null,
    format: 'premisewire/recheck/1', outcome: current ? outcome : withheld,
    request: previous.request, reused: current ? indices(reused) : [] };
}

/** Encode the changed, requested and reused job masks followed by new disclosures only. */
export function packRefresh(packet) {
  const { selected, reused } = refreshMasks(packet);
  const data = Buffer.alloc(REFRESH_HEADER);
  data.write('PWR1');
  data.write(packet.request, 4, 'hex');
  data.write(packet.after, 36, 'hex');
  data.writeBigUInt64BE(BigInt(packet.attempt), 68);
  data.writeUInt16BE(packet.changed, 76);
  data.writeUInt16BE(selected, 78);
  data.writeUInt16BE(reused, 80);
  return Buffer.concat([data, ...packet.rows.filter(row => row !== null).map(packRow)]);
}

export function unpackRefresh(bytes) {
  check(bytes instanceof Uint8Array && bytes.byteLength >= REFRESH_HEADER && bytes.byteLength <= LIMIT,
    'Invalid refresh length');
  const data = Buffer.from(bytes);
  check(data.toString('latin1', 0, 4) === 'PWR1', 'Unknown refresh format');
  const selected = data.readUInt16BE(78), reused = data.readUInt16BE(80);
  check(!(reused & ~selected), 'Reuse mask exceeds selection');
  const ask = indices(selected);
  const rows = unpackRows(data, REFRESH_HEADER, indices(selected & ~reused).length);
  let next = 0;
  const packet = { after: data.toString('hex', 36, 68), ask,
    attempt: Number(data.readBigUInt64BE(68)), changed: data.readUInt16BE(76), format: REFRESH,
    request: data.toString('hex', 4, 36), rows: ask.map(i => changedAt(reused, i) ? null : rows[next++]) };
  check(packRefresh(packet).equals(data), 'Expected a canonical binary refresh');
  return packet;
}
