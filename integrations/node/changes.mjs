/** Replay ordinary goal changes from a host's validated policy and pinned histories. */
import { createHash } from 'node:crypto';
import { encodeChallenge as encode } from './challenge.mjs';
import { Writer } from './writer.mjs';

const hash = value => createHash('sha256').update(encode(value)).digest('hex');
const atom = literal => literal.replace(/^!/, '');
const opposite = literal => literal.startsWith('!') ? literal.slice(1) : '!' + literal;
const check = ok => { if (!ok) throw new Error('Invalid change replay inputs'); };

function compile({ name, sources, rules }, goal) {
  const names = Object.keys(sources).sort();
  check(names.length && names.length <= 32 && Array.isArray(rules) && rules.length <= 128);
  const permissions = Object.fromEntries(names.map(k => [k, sources[k].toSorted()]));
  const declarations = rules.map(r => [r.id, r.head, r.body.toSorted()]);
  declarations.sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0);
  const policy = hash(['premisewire/1', name, permissions, declarations]);
  const writers = new Map(names.map(agent => [agent, new Writer({ policy, sources, agent })]));

  // Include inactive paths in the receipt, and settle both signs of each
  // derived atom before evaluating the rules that consume it.
  const inputs = new Set(Object.values(sources).flat());
  const relevant = new Set(), visiting = new Set(), ordered = [];
  function visit(key) {
    if (relevant.has(key)) return;
    check(!visiting.has(key));
    visiting.add(key);
    const group = rules.filter(r => atom(r.head) === key);
    check(inputs.has(key) || group.length);
    for (const rule of group) for (const term of rule.body) visit(atom(term));
    ordered.push(...group);
    visiting.delete(key);
    relevant.add(key);
  }
  visit(goal);
  function evaluate(counts) {
    const support = new Set(counts.keys());
    for (const { head, body } of ordered) {
      if (body.every(x => support.has(x) && !support.has(opposite(x)))) support.add(head);
    }
    const no = support.has('!' + goal);
    return support.has(goal) ? (no ? 'conflict' : 'supported') : (no ? 'refuted' : 'unknown');
  }
  return { policy, writers, relevant, evaluate };
}

function interval({ policy, events, opening, before_snapshot, after_snapshot, goal, order }) {
  check(Array.isArray(events) && events.length <= 2048);
  const { policy: pid, writers, relevant, evaluate } = compile(policy, goal);
  const start = new Map(), end = new Map(), tips = new Map(), base = new Map();
  const queues = new Map([...writers.keys()].map(name => [name, []]));
  const suffix = new Map();
  for (const { agent, kind, seq, value, prev, evidence } of events) {
    const writer = writers.get(agent);
    const [n, prior] = tips.get(agent) ?? [0, pid];
    check(writer && seq === n + 1 && prev === prior && (kind === 'assert' || kind === 'retract'));
    const id = writer[kind](value, evidence);
    const tip = writer.cursor()[agent];
    tips.set(agent, tip);

    // A retraction affects the original assertion's atom, even if the
    // assertion predates the opening. Only relevant facts need storage.
    const literal = kind === 'assert' ? value : end.get(value);
    const touches = literal !== undefined && relevant.has(atom(literal));
    const apply = active => {
      if (touches && kind === 'assert') active.set(id, value);
      if (kind === 'retract') active.delete(value);
    };
    apply(end);
    if (Object.hasOwn(opening, agent) && seq <= opening[agent][0]) {
      apply(start);
      base.set(agent, tip);
    } else {
      const fact = kind === 'assert' ? id : value;
      const item = { id, agent, literal, touches, fact, tip, delta: kind === 'assert' ? 1 : -1 };
      queues.get(agent).push(item);
      suffix.set(id, item);
    }
  }
  check(encode(Object.fromEntries(base)) === encode(opening));
  check(hash([pid, opening]) === before_snapshot);
  check(hash([pid, Object.fromEntries(tips)]) === after_snapshot);

  let streams = [...queues.values()].filter(stream => stream.length);
  if (order === null) {
    check(suffix.size <= 64 && streams.reduce((n, s) => n * (s.length + 1), 1) <= 4096);
  } else {
    check(Array.isArray(order) && order.length === suffix.size);
    streams = [Array.from(order, id => {
      const item = suffix.get(id);
      check(item && queues.get(item.agent).shift() === item);
      return item;
    })];
  }
  const counts = new Map();
  for (const literal of start.values()) counts.set(literal, (counts.get(literal) ?? 0) + 1);
  const different = start.size !== end.size || [...start.keys()].some(id => !end.has(id));
  const snapshot = cursor => hash([pid, cursor]);
  return { evaluate, counts, streams, different, snapshot, length: suffix.size };
}

function apply(counts, event) {
  if (!event.touches) return;
  const n = (counts.get(event.literal) ?? 0) + event.delta;
  if (n) counts.set(event.literal, n);
  else counts.delete(event.literal);
}

// Build a layer at each distance from the opening. Prefixes with the same
// per-writer lengths have identical active inputs and share a single node.
function graph({ evaluate, counts, streams }) {
  const root = { status: evaluate(counts), edges: [] };
  const nodes = [root];
  let layer = [{ node: root, offsets: streams.map(() => 0), active: counts }];
  while (layer.length) {
    const next = new Map();
    for (const { node, offsets, active } of layer) {
      streams.forEach((stream, i) => {
        const event = stream[offsets[i]];
        if (!event) return;
        const at = offsets.slice();
        at[i]++;
        const key = at.join(',');
        if (!next.has(key)) {
          const copy = new Map(active);
          apply(copy, event);
          const child = { status: evaluate(copy), edges: [] };
          nodes.push(child);
          next.set(key, { node: child, offsets: at, active: copy });
        }
        const target = next.get(key).node;
        const status = target.status;
        const change = status !== node.status ? 'verdict' : event.touches ? 'evidence' : 'none';
        node.edges.push({ target, step: { event: event.id, status, change } });
      });
    }
    layer = [...next.values()];
  }
  for (const node of nodes.toReversed()) {
    node.total = node.edges.length ? node.edges.reduce((n, edge) => n + edge.target.total, 0n) : 1n;
  }
  return nodes;
}

const bit = { unknown: 1, supported: 2, refuted: 4, conflict: 8 };
const tests = {
  changed: step => step.change === 'verdict',
  conflict: step => step.status === 'conflict',
  evidence_only: step => step.change === 'evidence',
  returned: (step, seen) => step.change === 'verdict' && (seen & bit[step.status]) !== 0,
};

// Count matching completions backwards, conditional on no hit yet. Only
// returns depend on which statuses have been seen before the next edge.
function finding(nodes, name) {
  const root = nodes[0], test = tests[name];
  const visit = status => name === 'returned' ? bit[status] : 0;
  const matches = ({ target, step }, seen, hit) => hit || test(step, seen)
    ? target.total : target.counts[seen | visit(step.status)];
  for (const node of nodes.toReversed()) {
    node.counts = Array.from({ length: name === 'returned' ? 16 : 1 }, (_, seen) =>
      node.edges.reduce((n, edge) => n + matches(edge, seen, false), 0n));
  }
  const initial = name === 'conflict' && root.status === 'conflict';
  const count = initial ? root.total : root.counts[visit(root.status)];
  // Walk the first feasible branch at each fork. Edges are in writer order.
  function witness(want) {
    if (want ? count === 0n : count === root.total) return null;
    let node = root, seen = visit(root.status), hit = initial;
    const ids = [];
    while (node.edges.length) {
      const { step, target } = node.edges.find(edge => {
        const yes = matches(edge, seen, hit);
        return want ? yes > 0n : yes < edge.target.total;
      });
      ids.push(step.event);
      hit ||= test(step, seen);
      seen |= visit(step.status);
      node = target;
    }
    return ids;
  }
  const result = count === 0n ? 'never' : count === root.total ? 'always' : 'sometimes';
  return { result, count: String(count), yes: witness(true), no: witness(false) };
}

/** The host selects both snapshots, a validated policy, a goal and the order mode. */
export function traceChanges(host) {
  const { before_snapshot, after_snapshot, goal, order } = host;
  const window = interval(host), nodes = graph(window);
  const steps = order === null ? null : nodes.slice(0, -1).map(node => node.edges[0].step);
  return {
    format: 'premisewire/changes/1', before_snapshot, after_snapshot, goal,
    mode: order === null ? 'all' : 'ordered', before: nodes[0].status, after: nodes.at(-1).status,
    events: window.length, positions: nodes.length, orders: String(nodes[0].total),
    evidence_changed: window.different, steps,
    findings: Object.fromEntries(Object.keys(tests).map(name => [name, finding(nodes, name)])),
  };
}

function verifyReport(wire, host, replay) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) ||
      Buffer.byteLength(wire) > 1024 * 1024) throw new Error('Expected a report up to 1 MiB');
  const text = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const expected = replay(host);
  if (encode(expected) !== (text.endsWith('\n') ? text.slice(0, -1) : text)) {
    throw new Error('Change report does not match replay');
  }
  return expected;
}

/** Compare untrusted canonical UTF-8 bytes with an independent replay. */
export function verifyChanges(wire, host) {
  return verifyReport(wire, host, traceChanges);
}

// Shared replay internals for the visibility reader.
export { apply as _apply, graph as _graph, interval as _interval, verifyReport as _verifyReport };
