/** Replay the decision visible at each commit or known endpoint of a gap. */
import { _apply, _graph, _interval, _verifyReport } from './changes.mjs';

function orderedIds(boundaries) {
  const ids = [];
  if (!Array.isArray(boundaries) || boundaries.length > 2048) {
    throw new Error('Expected a list of observation boundaries');
  }
  for (const group of boundaries) {
    if (!group || typeof group !== 'object' || Array.isArray(group) ||
        Reflect.ownKeys(group).length !== 2 || !Object.hasOwn(group, 'events') ||
        !Object.hasOwn(group, 'kind') || !['commit', 'gap'].includes(group.kind) ||
        !Array.isArray(group.events) || !group.events.length ||
        ids.length + group.events.length > 2048) {
      throw new Error('Expected a commit or gap with new events');
    }
    for (const id of group.events) ids.push(id);
  }
  return ids;
}

// The interval check has verified each sender's numeric sequence. Only
// cross-writer order within one commit or gap is irrelevant.
function byWriter(events) {
  const queues = new Map();
  for (const event of events) {
    if (!queues.has(event.agent)) queues.set(event.agent, []);
    queues.get(event.agent).push(event);
  }
  return [...queues.keys()].sort().map(agent => queues.get(agent));
}

/** Use the host's trusted group boundaries even when the packet sorts by writer. */
export function traceVisibility(host) {
  const { before_snapshot, after_snapshot, goal, boundaries } = host;
  const order = orderedIds(boundaries);
  const { evaluate, counts, streams: [events], different, snapshot } = _interval({ ...host, order });
  const cursor = { ...host.opening };
  const before = evaluate(counts), seen = new Set([before]), steps = [];
  let previous = before, returned = false, evidenceOnly = false, complete = true;
  let offset = 0, remaining = 8192;
  for (const group of boundaries) {
    const items = events.slice(offset, offset + group.events.length);
    offset += items.length;
    const streams = byWriter(items);

    // Hypothetical prefixes never enter the set of observed decisions.
    // The graph visits each position once in order of distance from the opening.
    const size = streams.reduce((n, stream) => n * (1 + stream.length), 1);
    let interior = null;
    if (size <= 4096 && size - 2 <= remaining) {
      remaining -= size - 2;
      const nodes = size === 2 ? [] : _graph({ counts, evaluate, streams }).slice(1, -1);
      interior = [...new Set(nodes.map(node => node.status))].sort();
    }

    // A new fact and its withdrawal cancel. A replacement with the same
    // literal but a new ID changes the evidence even with identical counts.
    const toggled = new Set();
    for (const event of items) {
      cursor[event.agent] = event.tip;
      _apply(counts, event);
      if (event.touches && !toggled.delete(event.fact)) toggled.add(event.fact);
    }
    const status = evaluate(counts);
    const change = status !== previous ? 'verdict' : toggled.size ? 'evidence' : 'none';
    if (group.kind === 'gap') complete = false;
    else if (change === 'evidence') evidenceOnly = true;
    if (status !== previous && seen.has(status)) returned = true;
    seen.add(status);
    previous = status;
    steps.push({
      kind: group.kind, events: streams.flat().map(event => event.id),
      snapshot: snapshot(cursor), status, change, interior,
    });
  }
  const answer = hit => hit ? 'yes' : complete ? 'no' : 'unknown';
  return {
    format: 'premisewire/visibility/1', before_snapshot, after_snapshot, goal,
    before, after: previous, events: events.length, complete, evidence_changed: different, steps,
    findings: {
      changed: answer(seen.size > 1), returned: answer(returned),
      conflict: answer(seen.has('conflict')), evidence_only: answer(evidenceOnly),
    },
  };
}

/** Verify canonical UTF-8 report bytes against the receiver's own trusted inputs. */
export function verifyVisibility(wire, host) {
  return _verifyReport(wire, host, traceVisibility);
}
