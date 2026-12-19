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

function solve(row, policy, policyDigest, goal) {
  if (!types.isUint8Array(policy) || !policy.byteLength || policy.byteLength > 8192) {
    throw new Error('Expected up to 8192 interval policy bytes');
  }
  const bytes = Buffer.from(policy);
  if (createHash('sha256').update(bytes).digest('hex') !== policyDigest) {
    throw new Error('Interval policy digest differs');
  }
  const states = new Map([['interval.checked', 'supported']]);
  for (const [key, name] of fields) {
    states.set(name, row[key] === 'yes' ? 'supported' : row[key] === 'no' ? 'refuted' : 'unknown');
  }
  const groups = parse(bytes, states, goal);
  const fired = evaluate(groups, states);
  // Only derived atoms are legal goals for subsequent questions.
  states.delete('interval.checked');
  for (const [, input] of fields) states.delete(input);
  return { bytes, states, fired };
}

function check(feed, policy, host) {
  const row = reviewInterval(feed, host);
  if (row.action === 'deny') return { decision: row };
  const { policyDigest, goal } = host;
  const { bytes, states, fired } = solve(row, policy, policyDigest, goal);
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

function snapshot(host) {
  if (!record(host) || !data(host, 'grant')) throw new Error('Expected a queue grant');
  const { grant } = host;
  if (['none', 'status', 'receipt'].includes(grant)) return null;
  if (grant !== 'both' ||
      !exact(host, ['grant', 'case', 'expected', 'opening', 'epoch', 'reviewer', 'questions'])) {
    throw new Error('Expected complete queue authority');
  }
  const { case: caseId, expected, opening, epoch, reviewer, questions: items } = host;
  if (!validName(caseId) || !pin(expected) || !positive(epoch) || !validName(reviewer) ||
      !exact(opening, ['case', 'revision', 'fingerprint', 'digest']) || opening.case !== caseId ||
      !positive(opening.revision) || !pin(opening.fingerprint) || !pin(opening.digest)) {
    throw new Error('Invalid queue target, opening, epoch or reviewer');
  }
  if (types.isProxy(items) || !Array.isArray(items) || Object.getPrototypeOf(items) !== Array.prototype ||
      items.length < 1 || items.length > 32 || Reflect.ownKeys(items).length !== items.length + 1) {
    throw new Error('Expected 1–32 queue questions');
  }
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
  return { grant, caseId, expected, opening: { ...opening }, epoch, reviewer, questions };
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
      const { states, fired } = solve(row, loadPolicy(policy), policy, goal);
      if (!current()) return denied;
      results.set(policy, { states, fired });
    }
    const { states, fired } = results.get(policy);
    if (!states.has(goal)) throw new Error('Expected an unsigned derived interval goal');
    answers.push({ policy, goal, status: states.get(goal), fired: [...fired] });
  }
  const decision = { ...row, epoch: initial.epoch, reviewer: initial.reviewer, answers };
  const stamp = mode === 'decide' ? null : createHash('sha256').update(queueDomain)
    .update(encodeChallenge(decision)).update('\n').digest();
  const differs = mode === 'verify' && (!types.isUint8Array(proposed) || !stamp.equals(proposed));
  // A last-minute withdrawal must withhold even the outcome of a comparison.
  if (!current()) return denied;
  if (differs) throw new Error('queue delivery differs');
  return mode === 'offer' ? stamp : decision;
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
