/** Evaluate a pinned interval policy and recheck a delivery against local evidence. */
import { createHash } from 'node:crypto';
import { encodeChallenge } from './challenge.mjs';
import { reviewInterval } from './review-interval.mjs';

const fields = [['current', 'checks.pass'], ['continuous', 'checks.steady'],
  ['citation', 'citation.matches']];
const source = 'source observer interval.checked checks.pass checks.steady citation.matches';
const domain = 'premisewire/interval-decision/1\n';
const atom = name => name.length <= 64 && /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/.test(name);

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
    if (rule !== 'rule' || arrow !== '<-' || !/^[a-z][a-z0-9_-]{0,47}$/.test(id) ||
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

function evaluate(groups, states, goal) {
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
  return { status: states.get(goal), fired: fired.sort() };
}

function check(feed, policy, host) {
  const row = reviewInterval(feed, host);
  if (row.action === 'deny') return { decision: row };
  const { policyDigest, goal } = host;
  if (!(policy instanceof Uint8Array) || !policy.byteLength || policy.byteLength > 8192) {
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
  const result = evaluate(groups, states, goal);
  return { decision: { ...row, policy: policyDigest, goal, ...result }, bytes };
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
