/** Compare independently authenticated authority and recipient checkpoints. */
import { createHash } from 'node:crypto';

const MAX_BYTES = 256 * 1024;
const SCOPES = new Set(['inputs', 'dependencies', 'network', 'snapshot']);
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const DIGEST = /^[a-f0-9]{64}$/;

function digest(value) {
  return typeof value === 'string' && DIGEST.test(value);
}

function same(a, b) {
  return a.length === b.length && a.every((name, i) => name === b[i]);
}

function keys(record) {
  if (record === null || typeof record !== 'object' || Array.isArray(record)) {
    throw new TypeError('Expected a checkpoint object');
  }
  // Every allowed key is ASCII and starts with a letter. JSON.parse preserves
  // their insertion order, so checking each level also enforces sorted keys.
  const names = Object.keys(record);
  if (names.some((name, i) => i > 0 && names[i - 1] >= name)) {
    throw new Error('Expected canonical checkpoint key order');
  }
  return names;
}

function validateWriters(writers) {
  const agents = keys(writers);
  if (agents.length > 32 || !agents.every(agent => NAME.test(agent) && agent !== 'links')) {
    throw new Error('Invalid checkpoint writers');
  }
  let total = 0;
  for (const tip of Object.values(writers)) {
    if (tip === null) continue;
    if (!Array.isArray(tip) || tip.length !== 2 || !Number.isInteger(tip[0]) ||
        tip[0] < 1 || tip[0] > 2048 || !digest(tip[1])) {
      throw new Error('Invalid checkpoint tip');
    }
    total += tip[0];
  }
  if (total > 2048) throw new Error('Too many events in a checkpoint node');
}

function validEpoch(value) {
  return Number.isSafeInteger(value) && value >= 1;
}

function parse(wire, node, scope, ordered = false) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) ||
      Buffer.byteLength(wire) > MAX_BYTES) {
    throw new TypeError('Expected up to 256 KiB of UTF-8 checkpoint JSON');
  }
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const packet = JSON.parse(text);
  const fields = keys(packet);
  if (ordered && (fields.shift() !== 'epoch' || !validEpoch(packet.epoch))) {
    throw new Error('Expected an ordered authority checkpoint');
  }
  if (packet.format !== 'premisewire/checkpoint/1' || packet.node !== node || packet.scope !== scope) {
    throw new Error('Checkpoint differs from registered scope or target');
  }
  if (scope === 'snapshot') {
    if (!same(fields, ['format', 'node', 'scope', 'snapshot']) || !digest(packet.snapshot)) {
      throw new Error('Invalid snapshot checkpoint');
    }
  } else {
    if (!same(fields, ['format', 'node', 'policy', 'scope', 'unavailable', 'writers']) ||
        !digest(packet.policy)) throw new Error('Invalid writer checkpoint');
    const nodes = keys(packet.writers);
    if (nodes.length > 32 || !nodes.includes(node) || !nodes.every(name => NAME.test(name))) {
      throw new Error('Invalid checkpoint nodes');
    }
    const missing = packet.unavailable;
    if (!Array.isArray(missing) || !missing.every((name, i) =>
      nodes.includes(name) && (!i || missing[i - 1] < name))) {
      throw new Error('Invalid checkpoint availability');
    }
    for (const agents of Object.values(packet.writers)) validateWriters(agents);
  }
  if (JSON.stringify(packet) !== text) throw new Error('Expected canonical checkpoint JSON');
  return packet;
}

function compare(required, local, scope, prefixAt) {
  const checkpoint = createHash('sha256').update(JSON.stringify(required)).digest('hex');
  const gate = { behind: [], checkpoint, fork: [], scope, state: 'ready', unavailable: [] };
  if (scope === 'snapshot') {
    if (required.snapshot !== local.snapshot) gate.state = 'mismatch';
    return gate;
  }

  const names = Object.keys(required.writers);
  if (required.policy !== local.policy || !same(names, Object.keys(local.writers)) ||
      !names.every(name => same(Object.keys(required.writers[name]), Object.keys(local.writers[name])))) {
    throw new Error('Checkpoint policies, nodes or writers differ');
  }
  gate.unavailable = [...new Set([...required.unavailable, ...local.unavailable])].sort();
  for (const name of names) {
    let behind = false, fork = false;
    for (const [agent, tip] of Object.entries(required.writers[name])) {
      if (tip === null) continue;
      const current = local.writers[name][agent];
      if (current === null || current[0] < tip[0]) {
        behind = true;
        continue;
      }
      // A longer history can have forked before the required position.
      const proof = current[0] === tip[0] ? current[1] : prefixAt?.(name, agent, tip[0]);
      if (!digest(proof)) throw new Error('Missing local prefix digest');
      if (proof !== tip[1]) fork = true;
    }
    if (behind) gate.behind.push(name);
    if (fork) gate.fork.push(name);
  }
  gate.state = ['fork', 'unavailable', 'behind'].find(reason => gate[reason].length) ?? 'ready';
  return gate;
}

/** The host supplies local prefix digests and persists the highest epoch per replacement chain. */
export function checkCheckpoint(authorityWire, localWire, node, scope, prefixAt, highestSeen) {
  if (typeof node !== 'string' || !NAME.test(node) || !SCOPES.has(scope)) {
    throw new TypeError('Expected a target and checkpoint scope');
  }
  // Opt in from the host's records. An incoming message cannot disable ordering.
  const ordered = arguments.length >= 6;
  if (ordered && highestSeen !== null &&
      (typeof highestSeen !== 'object' || Array.isArray(highestSeen) ||
       !same(Object.keys(highestSeen).sort(), ['checkpoint', 'epoch']) ||
       !validEpoch(highestSeen.epoch) || !digest(highestSeen.checkpoint))) {
    throw new TypeError('Expected null or the highest observed epoch and checkpoint digest');
  }
  const required = parse(authorityWire, node, scope, ordered);
  const local = parse(localWire, node, scope);
  const gate = compare(required, local, scope, prefixAt);
  if (!ordered) return gate;

  const { epoch } = required;
  const prior = highestSeen?.epoch ?? 0;
  if (epoch === prior && gate.checkpoint !== highestSeen.checkpoint) {
    throw new Error('Conflicting checkpoints for the same epoch');
  }
  return {
    behind: gate.behind,
    checkpoint: gate.checkpoint,
    epoch,
    fork: gate.fork,
    minimum_epoch: Math.max(epoch, prior),
    scope,
    state: epoch < prior ? 'older' : gate.state,
    unavailable: gate.unavailable,
  };
}
