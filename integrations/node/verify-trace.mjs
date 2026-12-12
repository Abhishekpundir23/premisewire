/** Verify cross-agent receipts and the review list against two trusted network captures. */
import { createHash } from 'node:crypto';

const MAX_BYTES = 8 * 1024 * 1024;
const DIGEST = /^[0-9a-f]{64}$/;
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const ATOM = /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/;
const STATUS = new Set(['supported', 'refuted', 'conflict', 'unknown']);

// Every string in this format is an ASCII identifier, status or digest.
function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value !== null && typeof value === 'object') {
    const fields = Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + canonical(value[k]));
    return '{' + fields.join(',') + '}';
  }
  return JSON.stringify(value);
}

function hash(value) {
  return createHash('sha256').update(canonical(value)).digest('hex');
}

function atom(value) {
  return typeof value === 'string' && value.length <= 64 && ATOM.test(value);
}

function digest(value) {
  return typeof value === 'string' && DIGEST.test(value);
}

function keys(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError('Expected a JSON object');
  }
  return Object.keys(value).sort();
}

function fields(value, names) {
  if (canonical(keys(value)) !== canonical(names)) throw new Error('Incorrect capture fields');
}

function validate(capture, pin) {
  fields(capture, ['fingerprint', 'format', 'name', 'nodes', 'unavailable']);
  const { fingerprint, ...body } = capture;
  const { name, nodes, unavailable } = body;
  const ids = keys(nodes);
  if (body.format !== 'premisewire/network/1' || !atom(name) || !ids.length || ids.length > 32 ||
      !ids.every(id => NAME.test(id))) throw new Error('Invalid network');
  if (!Array.isArray(unavailable) || unavailable.length > ids.length ||
      !unavailable.every((id, i) => ids.includes(id) && (!i || unavailable[i - 1] < id))) {
    throw new Error('Expected sorted unique unavailable nodes');
  }

  let links = 0;
  const policies = new Set();
  for (const id of ids) {
    const node = nodes[id];
    fields(node, ['goal', 'local', 'policy', 'receipt', 'snapshot', 'status', 'uses']);
    const local = unavailable.includes(id) ? node.local === null : digest(node.local);
    const decision = node.status === null ? node.receipt === null :
      STATUS.has(node.status) && digest(node.receipt);
    if (!atom(node.goal) || !digest(node.policy) || policies.has(node.policy) ||
        !digest(node.snapshot) || !local || !decision) {
      throw new Error('Invalid decision for ' + id);
    }
    policies.add(node.policy);
    const aliases = keys(node.uses);
    links += aliases.length;
    const parents = Object.values(node.uses);
    if (links > 128 || !aliases.every(atom) || !parents.every(parent => ids.includes(parent)) ||
        new Set(parents).size !== aliases.length) throw new Error('Invalid links for ' + id);
  }
  if (!digest(pin) || pin !== fingerprint || pin !== hash(body)) throw new Error('Wrong capture pin');
  return ids;
}

function checkReceipt(capture, id, blocked) {
  const node = capture.nodes[id];
  if ((node.status === null) !== blocked) throw new Error('Incorrect availability for ' + id);
  if (blocked) return;
  const links = Object.fromEntries(Object.entries(node.uses).map(([alias, parent]) =>
    [alias, [parent, capture.nodes[parent].receipt]]));
  const expected = hash(['premisewire/decision/1', capture.name, id, node.policy, node.goal,
    node.local, node.status, links]);
  if (node.receipt !== expected) throw new Error('Incorrect decision receipt for ' + id);
}

function trace(before, after, ids) {
  const nodes = {};
  const visiting = new Set();
  function visit(id) {
    if (Object.hasOwn(nodes, id)) return;
    if (visiting.has(id)) throw new Error('Cycle in network');
    visiting.add(id);
    const old = before.nodes[id], next = after.nodes[id];
    if (old.goal !== next.goal || old.policy !== next.policy ||
        canonical(old.uses) !== canonical(next.uses)) throw new Error('Different binding for ' + id);
    const parents = Object.values(old.uses).sort();
    parents.forEach(visit);
    visiting.delete(id);

    const absent = after.unavailable.includes(id);
    const localChanged = absent ? null : old.local !== next.local;
    const via = parents.filter(parent => nodes[parent].state !== 'current');
    const origins = new Set(via.flatMap(parent => nodes[parent].origins));
    const missing = new Set(via.flatMap(parent => nodes[parent].missing));
    if (absent) missing.add(id);
    if (absent || localChanged) origins.add(id);
    const blocked = missing.size > 0;
    checkReceipt(before, id, false);
    checkReceipt(after, id, blocked);

    // A policy sees upstream verdicts. Renewed upstream receipts alone
    // invalidate the citation but cannot change the local rule result.
    if (localChanged && old.snapshot === next.snapshot) throw new Error('Inconsistent local evidence');
    if (!blocked && !localChanged && old.status !== next.status &&
        parents.every(p => before.nodes[p].status === after.nodes[p].status)) {
      throw new Error('Verdict changed without a changed input');
    }
    const state = blocked ? 'blocked' : old.status !== next.status ? 'changed' :
      old.receipt !== next.receipt ? 'renew' : 'current';
    nodes[id] = {
      state, local_changed: localChanged, via,
      origins: [...origins].sort(), missing: [...missing].sort(),
    };
  }
  ids.forEach(visit);
  const group = state => ids.filter(id => nodes[id].state === state);
  return {
    format: 'premisewire/trace/1', before, after, nodes,
    review: ids.filter(id => nodes[id].state !== 'current'),
    changed: group('changed'), renew: group('renew'), blocked: group('blocked'), current: group('current'),
  };
}

/** Supply fingerprints for a trusted, ordered pair validated against the original histories. */
export function verifyTrace(wire, expectedBefore, expectedAfter) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) ||
      Buffer.byteLength(wire) > MAX_BYTES) throw new TypeError('Expected up to 8 MiB of UTF-8 JSON');
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const { before, after } = JSON.parse(text);
  const ids = validate(before, expectedBefore);
  const later = validate(after, expectedAfter);
  if (before.unavailable.length || before.name !== after.name || canonical(ids) !== canonical(later)) {
    throw new Error('Incompatible network captures');
  }
  const result = trace(before, after, ids);
  // A canonical byte comparison also catches duplicates, extra fields and reordered arrays.
  if (canonical(result) !== text) throw new Error('Report differs from recomputed trace');
  return result;
}
