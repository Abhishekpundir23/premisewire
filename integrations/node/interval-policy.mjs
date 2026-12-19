/** Evaluate a pinned interval policy and recheck a delivery against local evidence. */
import { createHash } from 'node:crypto';
import { isDeepStrictEqual, types } from 'node:util';
import { encodeChallenge } from './challenge.mjs';
import { reviewInterval } from './review-interval.mjs';

const fields = [['current', 'checks.pass'], ['continuous', 'checks.steady'],
  ['citation', 'citation.matches']];
const source = 'source observer interval.checked checks.pass checks.steady citation.matches';
const domain = 'premisewire/interval-decision/1\n';
const queueDomain = 'premisewire/policy-queue/1\n';
const contractDomain = 'premisewire/review-contract/1\n';
const tableDomain = 'premisewire/decision-table/1\n';
const validName = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
const atom = value => typeof value === 'string' && value.length <= 64 &&
  /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/.test(value);
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const positive = value => Number.isSafeInteger(value) && value > 0;

function literal(text) {
  const negative = text.startsWith('!');
  const name = negative ? text.slice(1) : text;
  if (!atom(name)) throw new Error('Invalid interval policy literal');
  return { name, negative };
}

// The canonical profile accepts exactly one fixed source, 1–32 rules and no events.
// Decode one byte per character so high bits cannot disappear during ASCII validation.
function parse(bytes, inputs, goal) {
  const [header, declaration, ...lines] = bytes.toString('latin1').split('\n');
  if (!header.startsWith('wire 1 ') || !atom(header.slice(7)) || declaration !== source ||
      lines.pop() !== '' || lines.length < 1 || lines.length > 32) {
    throw new Error('Expected a canonical interval policy');
  }
  const groups = new Map();
  const ids = new Set();
  for (const line of lines) {
    const [rule, id, head, arrow, ...tail] = line.split(' ');
    if (rule !== 'rule' || arrow !== '<-' || !validName(id) ||
        ids.has(id) || tail.length % 2 !== 1 || tail.length > 31) {
      throw new Error('Invalid interval policy rule');
    }
    ids.add(id);
    const { name, negative } = literal(head);
    if (inputs.has(name)) throw new Error('Interval inputs cannot be derived');
    const body = [];
    const seen = new Set();
    for (let i = 0; i < tail.length; i += 2) {
      const term = literal(tail[i]);
      if ((i > 0 && tail[i - 1] !== '&') || seen.has(term.name)) {
        throw new Error('Invalid or repeated interval policy premise');
      }
      seen.add(term.name);
      body.push(term);
    }
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push({ id, negative, body });
  }
  if (!groups.has(goal)) throw new Error('Expected an unsigned derived interval goal');
  return groups;
}

function evaluate(groups, states) {
  const fired = [];
  // Resolve every rule for a head together. A conflict satisfies neither sign.
  // Visit even unused heads to reject undeclared inputs and cycles anywhere.
  while (groups.size) {
    const before = groups.size;
    for (const [name, rules] of groups) {
      if (rules.some(r => r.body.some(term => !states.has(term.name)))) continue;
      let positive = false, negative = false;
      for (const rule of rules) {
        if (rule.body.every(t => states.get(t.name) === (t.negative ? 'refuted' : 'supported'))) {
          fired.push(rule.id);
          if (rule.negative) negative = true;
          else positive = true;
        }
      }
      states.set(name, positive ? (negative ? 'conflict' : 'supported') :
        (negative ? 'refuted' : 'unknown'));
      groups.delete(name);
    }
    if (groups.size === before) throw new Error('Cyclic or undeclared interval policy premise');
  }
  return fired.sort();
}

const byteLength = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(Uint8Array.prototype),
  'byteLength').get;

function pinnedBytes(policy, policyDigest, limit = 8192) {
  // A loader may return a view over mutable storage. Copy just that view into
  // a dedicated buffer before checking the pin or calling a local evaluator.
  const size = types.isUint8Array(policy) ? byteLength.call(policy) : 0;
  if (!size || size > limit) {
    throw new Error(`Expected up to ${limit} interval policy bytes`);
  }
  const bytes = Buffer.alloc(size);
  bytes.set(policy);
  if (createHash('sha256').update(bytes).digest('hex') !== policyDigest) {
    throw new Error('Interval policy digest differs');
  }
  return bytes;
}

function solve(row, bytes, goal) {
  const states = new Map([['interval.checked', 'supported']]);
  for (const [key, name] of fields) {
    states.set(name, row[key] === 'yes' ? 'supported' : row[key] === 'no' ? 'refuted' : 'unknown');
  }
  const groups = parse(bytes, states, goal);
  const fired = evaluate(groups, states);
  // Only derived atoms are legal goals for subsequent questions.
  states.delete('interval.checked');
  for (const [, input] of fields) states.delete(input);
  return { states, fired };
}

function check(feed, policy, host) {
  const row = reviewInterval(feed, host);
  if (row.action === 'deny') return { decision: row };
  const { policyDigest, goal } = host;
  const bytes = pinnedBytes(policy, policyDigest);
  const { states, fired } = solve(row, bytes, goal);
  return { decision: { ...row, policy: policyDigest, goal, status: states.get(goal), fired }, bytes };
}

function encode(decision, bytes, kind) {
  if (kind === 'program') {
    const evidence = `${decision.case} ${decision.offset}..${decision.revision} sha256 ${decision.digest} goal ${decision.goal}`;
    const claims = ['interval.checked'];
    for (const [key, name] of fields) {
      if (decision[key] !== 'unknown') claims.push(decision[key] === 'yes' ? name : '!' + name);
    }
    const events = claims.map((claim, i) =>
      `observer:${i + 1} + ${claim} ${JSON.stringify(evidence)}\n`);
    return Buffer.concat([bytes, Buffer.from(events.join(''))]);
  }
  const json = Buffer.from(encodeChallenge(decision) + '\n');
  if (kind === 'json') return json;
  if (kind === 'stamp') return createHash('sha256').update(domain).update(json).digest();
  throw new Error('Invalid interval delivery kind');
}

/** The host supplies the policy digest and goal independently of the sender. */
export function intervalDecision(feed, policy, host) {
  return check(feed, policy, host).decision;
}

export function offerInterval(feed, policy, host, kind) {
  const { decision, bytes } = check(feed, policy, host);
  return decision.action === 'deny' ? null : encode(decision, bytes, kind);
}

/** Never run a supplied program. Compare the proposal with freshly computed local bytes. */
export function verifyInterval(proposed, feed, policy, host, kind) {
  const { decision, bytes } = check(feed, policy, host);
  if (decision.action === 'deny') return decision;
  const local = encode(decision, bytes, kind);
  if (!(proposed instanceof Uint8Array) || !local.equals(proposed)) {
    throw new Error('interval delivery differs');
  }
  return decision;
}

// Only accept records of own data properties. Do not invoke accessors while
// copying the host's authority or retain references into mutable host records.
function record(value) {
  return value !== null && typeof value === 'object' && !types.isProxy(value) &&
    [Object.prototype, null].includes(Object.getPrototypeOf(value));
}

function data(value, key) {
  const field = Object.getOwnPropertyDescriptor(value, key);
  return field?.enumerable && Object.hasOwn(field, 'value');
}

function exact(value, names) {
  return record(value) && Reflect.ownKeys(value).length === names.length &&
    names.every(key => data(value, key));
}

function approval(host, field) {
  const kind = field === 'questions' ? 'queue' : field;
  if (!record(host) || !data(host, 'grant')) throw new Error(`Expected a ${kind} grant`);
  const { grant } = host;
  if (['none', 'status', 'receipt'].includes(grant)) return null;
  if (grant !== 'both' ||
      !exact(host, ['grant', 'case', 'expected', 'opening', 'epoch', 'reviewer', field])) {
    throw new Error(`Expected complete ${kind} authority`);
  }
  const { case: caseId, expected, opening, epoch, reviewer } = host;
  if (!validName(caseId) || !pin(expected) || !positive(epoch) || !validName(reviewer) ||
      !exact(opening, ['case', 'revision', 'fingerprint', 'digest']) || opening.case !== caseId ||
      !positive(opening.revision) || !pin(opening.fingerprint) || !pin(opening.digest)) {
    throw new Error(`Invalid ${kind} target, opening, epoch or reviewer`);
  }
  return { grant, caseId, expected, opening: { ...opening }, epoch, reviewer };
}

function boundedList(items) {
  return !types.isProxy(items) && Array.isArray(items) && Object.getPrototypeOf(items) === Array.prototype &&
    items.length >= 1 && items.length <= 32 && Reflect.ownKeys(items).length === items.length + 1;
}

function snapshot(host) {
  const approved = approval(host, 'questions');
  if (!approved) return null;
  const items = host.questions;
  if (!boundedList(items)) throw new Error('Expected 1–32 queue questions');
  const questions = [], policies = new Set(), seen = new Set();
  for (let i = 0; i < items.length; i++) {
    if (!data(items, i) || !exact(items[i], ['policy', 'goal'])) {
      throw new Error('Expected exactly a policy digest and a goal');
    }
    const { policy, goal } = items[i];
    if (!pin(policy) || !atom(goal)) throw new Error('Invalid policy digest or queue goal');
    if (seen.has(policy + goal)) throw new Error('Duplicate queue question');
    seen.add(policy + goal);
    policies.add(policy);
    questions.push({ policy, goal });
  }
  if (policies.size > 8) throw new Error('Expected at most eight queue policies');
  return { ...approved, questions };
}

function deliver(decision, mode, proposed, current, stampDomain, mismatch) {
  const stamp = mode === 'decide' ? null : createHash('sha256').update(stampDomain)
    .update(encodeChallenge(decision)).update('\n').digest();
  const differs = mode === 'verify' && (!types.isUint8Array(proposed) || !stamp.equals(proposed));
  // A last-minute withdrawal must withhold even the outcome of a comparison.
  if (!current()) return mode === 'offer' ? null : { action: 'deny' };
  if (differs) throw new Error(mismatch);
  return mode === 'offer' ? stamp : decision;
}

function queue(authority, loadFeed, loadPolicy, mode, proposed) {
  const denied = mode === 'offer' ? null : { action: 'deny' };
  const initial = snapshot(authority());
  if (initial === null) return denied;
  const current = () => isDeepStrictEqual(initial, snapshot(authority()));
  const row = reviewInterval(loadFeed(), initial);
  if (!current()) return denied;

  // Keep the graph results for this call alone, even for non-adjacent goals.
  const results = new Map(), answers = [];
  for (const { policy, goal } of initial.questions) {
    if (!results.has(policy)) {
      const { states, fired } = solve(row, pinnedBytes(loadPolicy(policy), policy), goal);
      if (!current()) return denied;
      results.set(policy, { states, fired });
    }
    const { states, fired } = results.get(policy);
    if (!states.has(goal)) throw new Error('Expected an unsigned derived interval goal');
    answers.push({ policy, goal, status: states.get(goal), fired: [...fired] });
  }
  const decision = { ...row, epoch: initial.epoch, reviewer: initial.reviewer, answers };
  return deliver(decision, mode, proposed, current, queueDomain, 'queue delivery differs');
}

/** Evaluate one ordered queue under repeatedly checked host authority. */
export function decideQueue(authority, loadFeed, loadPolicy) {
  return queue(authority, loadFeed, loadPolicy, 'decide');
}

/** Bind all answers, the reviewer, epoch and evidence to one 32-byte stamp. */
export function offerQueue(authority, loadFeed, loadPolicy) {
  return queue(authority, loadFeed, loadPolicy, 'offer');
}

/** Rebuild every answer with fresh host inputs before accepting the delivery. */
export function verifyQueue(proposed, authority, loadFeed, loadPolicy) {
  return queue(authority, loadFeed, loadPolicy, 'verify', proposed);
}

function bindingSnapshot(pair, local) {
  if (!exact(pair, [local, 'rego', 'goals']) || !pin(pair[local]) || !pin(pair.rego) ||
      !boundedList(pair.goals)) {
    throw new Error('Expected two policy digests and 1–32 approved goals');
  }
  const goals = [];
  for (let i = 0; i < pair.goals.length; i++) {
    if (!data(pair.goals, i) || !atom(pair.goals[i]) || goals.includes(pair.goals[i])) {
      throw new Error('Expected distinct unsigned goals');
    }
    goals.push(pair.goals[i]);
  }
  return { [local]: pair[local], rego: pair.rego, goals };
}

function agreementSnapshot(host, field, local) {
  const approved = approval(host, field);
  if (!approved) return null;
  return { ...approved, [field]: bindingSnapshot(host[field], local) };
}

/** Internal copy in host format for reviewers checking two table approvals together. */
export function _tableApproval(host) {
  const approved = agreementSnapshot(host, 'table', 'artifact');
  if (!approved) throw new Error('Expected full table authority');
  const { caseId, ...fields } = approved;
  return { ...fields, case: caseId };
}

const tableFacts = ['current', 'continuous', 'citation'];
const factCodes = new Map([['yes', 'Y'], ['no', 'N'], ['unknown', 'U']]);
const tableStates = { S: 'supported', R: 'refuted', U: 'unknown', C: 'conflict' };
const preparedTables = new WeakMap();

function tableReader(bytes, { rego, goals }) {
  // latin1 preserves every input byte, including high bits. All accepted
  // headers, keys, separators and status codes below are exact ASCII.
  const [format, policy, facts, columns, ...lines] = bytes.toString('latin1').split('\n');
  if (format !== 'pwtable 1' || policy !== 'rego ' + rego ||
      facts !== 'facts current continuous citation' || columns !== 'goals ' + goals.join(' ') ||
      lines.pop() !== '' || lines.length !== 27) {
    throw new Error('Expected a canonical decision table for this approval');
  }
  const rows = Object.create(null);
  let i = 0;
  for (const a of 'YNU') for (const b of 'YNU') for (const c of 'YNU') {
    const key = a + b + c;
    const line = lines[i++];
    if (!line.startsWith(key + ' ') || line.length !== 4 + goals.length ||
        /[^SRUC]/.test(line.slice(4))) {
      throw new Error('Expected one ordered decision table row for ' + key);
    }
    rows[key] = line.slice(4);
  }
  Object.freeze(rows);
  return input => {
    if (!exact(input, tableFacts) || tableFacts.some(key => !factCodes.has(input[key]))) {
      throw new Error('Expected exactly three decision table facts');
    }
    const codes = rows[tableFacts.map(key => factCodes.get(input[key])).join('')];
    return Object.fromEntries(goals.map((goal, j) => [goal, tableStates[codes[j]]]));
  };
}

/** Check a whole table once. The handle retains no host, grant or evidence. */
export function prepareTable(raw, binding) {
  const approved = bindingSnapshot(binding, 'artifact');
  const bytes = pinnedBytes(raw, approved.artifact, 4096);
  const handle = Object.freeze({ evaluate: tableReader(bytes, approved) });
  // A structural imitation, proxy or clone must never bypass the byte checks.
  preparedTables.set(handle, approved);
  return handle;
}

function reviewAgreement(field, authority, loadFeed, loadPolicy, rego, mode, proposed) {
  const denied = mode === 'offer' ? null : { action: 'deny' };
  const table = field === 'table';
  const local = table ? 'artifact' : 'wire';
  const read = () => agreementSnapshot(authority(), field, local);
  const initial = read();
  if (!initial) return denied;
  const useRego = rego !== undefined;
  if (useRego && typeof rego !== 'function') throw new Error('Expected a local Rego evaluator');
  const current = () => isDeepStrictEqual(initial, read());
  const row = reviewInterval(loadFeed(), initial);
  if (!current()) return denied;

  const { opening, epoch, reviewer, [field]: binding } = initial;
  const { goals } = binding;
  const digest = binding[useRego ? 'rego' : local];
  const loaded = loadPolicy(digest);
  const prepared = table && !useRego && preparedTables.get(loaded);
  if (prepared && !isDeepStrictEqual(prepared, binding)) {
    throw new Error('Prepared table differs from the current approval');
  }
  const bytes = prepared ? null : pinnedBytes(loaded, digest, useRego ? 65536 : table ? 4096 : 8192);
  if (!current()) return denied;

  // Only the three verified facts cross into a table or local evaluator.
  // A Wire program can also derive internal goals outside the selected list.
  const facts = { current: row.current, continuous: row.continuous, citation: row.citation };
  let result;
  if (useRego) result = rego(bytes, facts);
  else if (table) result = prepared ? loaded.evaluate(facts) : tableReader(bytes, binding)(facts);
  else result = solve(row, bytes, goals[0]).states;
  if (!current()) return denied;
  if (useRego && !exact(result, goals)) throw new Error('Expected exactly the approved Rego goals');
  const answers = goals.map(goal => {
    const status = useRego || table ? result[goal] : result.get(goal);
    if (!['supported', 'refuted', 'conflict', 'unknown'].includes(status)) {
      throw new Error('Expected a derived status for every approved goal');
    }
    return { goal, status };
  });
  const decision = { ...row, reviewer, epoch, opening, [field]: binding, answers };
  return deliver(decision, mode, proposed, current, table ? tableDomain : contractDomain,
    field + ' delivery differs');
}

/** Omit the synchronous Rego callback to use the local PremiseWire rules. */
export function decideContract(authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('contract', authority, loadFeed, loadPolicy, rego, 'decide');
}

/** Bind both approved policy digests to one ordered set of conclusions. */
export function offerContract(authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('contract', authority, loadFeed, loadPolicy, rego, 'offer');
}

/** Recompute locally, even if the other service uses a different rule engine. */
export function verifyContract(proposed, authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('contract', authority, loadFeed, loadPolicy, rego, 'verify', proposed);
}

/** Evaluate using an approved table, a prepared handle or pinned local Rego. */
export function decideTable(authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('table', authority, loadFeed, loadPolicy, rego, 'decide');
}

/** Bind the source and artifact digests to the ordered conclusions and evidence. */
export function offerTable(authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('table', authority, loadFeed, loadPolicy, rego, 'offer');
}

/** Check a peer's delivery under fresh authority, including on prepared reads. */
export function verifyTable(proposed, authority, loadFeed, loadPolicy, rego) {
  return reviewAgreement('table', authority, loadFeed, loadPolicy, rego, 'verify', proposed);
}
