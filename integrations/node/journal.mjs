/** Exchange receiver commits after a trusted journal pin, with or without evidence. */
import { createHash } from 'node:crypto';
import { encodeChallenge as encode } from './challenge.mjs';
import { traceVisibility } from './visibility.mjs';
import { Writer } from './writer.mjs';

const MAX = 2048;
const END = 0x80, GAP = 0x40;
const INLINE = Buffer.from('PWJ1'), CACHED = Buffer.from('PWC1');
const HEADER = 36;
const CONTINUE = Symbol();
const fields = ['agent', 'evidence', 'kind', 'prev', 'seq', 'value'];
const hash = value => createHash('sha256').update(encode(value)).digest('hex');

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function shape(value, keys) {
  return value && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(k => Object.hasOwn(value, k));
}

// Keep host references out of the journal, including the policy used by later queries.
function empty(input, receiver) {
  check(typeof receiver === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(receiver),
    'Invalid journal receiver');
  const policy = structuredClone(input);
  const { name, sources, rules } = policy;
  const agents = Object.keys(sources).sort();
  check(agents.length >= 1 && agents.length <= 32 && Array.isArray(rules) && rules.length <= 128,
    'Invalid journal policy');
  const atoms = Object.fromEntries(agents.map(agent => [agent, sources[agent].toSorted()]));
  const declarations = rules.map(r => [r.id, r.head, r.body.toSorted()]);
  declarations.sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0);
  const pid = hash(['premisewire/1', name, atoms, declarations]);
  const writers = new Map(agents.map(agent => [agent, new Writer({ policy: pid, agent, sources })]));
  const snapshot = hash([pid, {}]);
  const root = hash(['premisewire/journal/1', receiver, snapshot]);
  return {
    policy, pid, receiver, agents, atoms, writers,
    events: [], boundaries: [], pins: [root], cursor: {}, tips: [], snapshot,
  };
}

function fork(state) {
  return {
    ...state, writers: new Map([...state.writers].map(([k, w]) => [k, w.fork()])),
    events: state.events.slice(), boundaries: state.boundaries.slice(), pins: state.pins.slice(),
    cursor: { ...state.cursor }, tips: state.tips.slice(),
  };
}

// Source order in the cache need only respect each individual writer.
function indexEvents(events) {
  check(Array.isArray(events) && events.length <= MAX, 'Expected at most 2048 journal events');
  const index = new Map(), counts = new Map();
  for (const row of events) {
    check(shape(row, fields) && typeof row.agent === 'string' &&
      row.seq === (counts.get(row.agent) ?? 0) + 1, 'Invalid journal event order or fields');
    counts.set(row.agent, row.seq);
    index.set(row.agent + ':' + row.seq, row);
  }
  return index;
}

function remainingCache(cache, prefix) {
  const index = indexEvents(cache);
  for (const row of prefix) {
    const id = row.agent + ':' + row.seq;
    const found = index.get(id);
    check(found && fields.every(key => found[key] === row[key]), 'Cache diverges from journal');
    index.delete(id);
  }
  return index;
}

// Only local Journal instances reach here. Match writer chains, independent of
// receiver and grouping. The cached frame still supplies every new boundary.
function checkedSuffix(prior, source, count) {
  check(source.pid === prior.pid, 'Cache policy mismatch');
  check(source.events.length === prior.events.length + count, 'Cache event count mismatch');
  const index = new Map();
  if (!count) {
    check(source.snapshot === prior.snapshot, 'Cache diverges from journal');
    return index;
  }

  // Every declared writer has a private Writer, even with no source events.
  // packet checks the saved sequence and tip before slicing the new rows.
  for (const [agent, writer] of source.writers) {
    const saved = Object.hasOwn(prior.cursor, agent) ? prior.cursor[agent] : null;
    const end = Object.hasOwn(source.cursor, agent) ? source.cursor[agent] : null;
    if (saved?.[0] === end?.[0] && saved?.[1] === end?.[1]) continue;
    const { events } = writer.packet(saved ? { [agent]: saved } : {});
    for (const row of events) index.set(agent + ':' + row.seq, row);
  }
  return index;
}

// A partial cache is an independently checked journal. Only its advances
// enter the transfer. A shorter local history must still match our prefix.
function advances(saved, local, index = null) {
  check(saved.pid === local.pid, 'Cache policy mismatch');
  let count = saved.events.length;
  const extra = Object.create(null);
  for (const [agent, tip] of Object.entries(local.cursor)) {
    const prior = Object.hasOwn(saved.cursor, agent) ? saved.cursor[agent] : null;
    const start = prior?.[0] ?? 0;
    if (tip[0] === start) {
      check(tip[1] === prior[1], 'Competing writer tip');
    } else if (tip[0] < start) {
      saved.writers.get(agent).packet({ [agent]: tip });
    } else {
      count += tip[0] - start;
      check(count <= MAX, 'Combined history exceeds the event limit');
      extra[agent] = tip;
      // Writer.packet verifies the tip before returning just the new rows.
      if (!prior && !index) continue;
      const { events } = local.writers.get(agent).packet(prior ? { [agent]: prior } : {});
      if (index) for (const row of events) index.set(agent + ':' + row.seq, row);
    }
  }
  return extra;
}

// Each checked Writer can encode its own PWB1 group, including the global
// writer index. Replace the single-writer headers with one closing snapshot.
function evidencePacket(state, base) {
  const active = Object.keys(state.cursor).sort();
  if (active.every(agent => Object.hasOwn(base, agent) && base[agent][0] === state.cursor[agent][0] &&
      base[agent][1] === state.cursor[agent][1])) return Buffer.alloc(0);
  const parts = [Buffer.from('PWB1'), Buffer.from(state.pid, 'hex'),
    Buffer.from(state.snapshot, 'hex'), Buffer.from([active.length])];
  for (const agent of active) {
    const since = Object.hasOwn(base, agent) ? { [agent]: base[agent] } : {};
    parts.push(state.writers.get(agent).binary(since).subarray(69));
  }
  return Buffer.concat(parts);
}

// After an exact PWC1 retry check, each repeated control accounts for one
// saved event. Undo just those positions to recover the original inventory.
function retryBase(state, local, count) {
  check(!Object.keys(advances(state, local)).length, 'Cache beyond saved history');
  const base = { ...state.cursor };
  for (let i = state.events.length - 1; i >= state.events.length - count; --i) {
    const { agent, seq, prev } = state.events[i];
    if (seq === 1) delete base[agent];
    else base[agent] = [seq - 1, prev];
  }
  for (const [agent, tip] of Object.entries(local.cursor)) {
    if (!Object.hasOwn(base, agent) || base[agent][0] < tip[0]) base[agent] = tip;
  }
  return base;
}

function next(state, agent) {
  const [n, prev] = Object.hasOwn(state.cursor, agent) ? state.cursor[agent] : [0, state.pid];
  return { seq: n + 1, prev };
}

function append(state, row) {
  check(state.events.length < MAX && row, 'Missing event or too many events');
  const { agent, seq, kind, value, evidence, prev } = row;
  const writer = state.writers.get(agent);
  const expected = next(state, agent);
  check(writer && (kind === 'assert' || kind === 'retract') &&
    seq === expected.seq && prev === expected.prev, 'Invalid journal writer chain');
  const id = writer[kind](value, evidence);
  const tip = writer.cursor()[agent];
  state.cursor[agent] = tip;
  state.tips.push(tip);
  state.events.push(Object.freeze({ agent, seq, kind, value, evidence, prev }));
  return id;
}

function finish(state, kind, ids) {
  state.snapshot = hash([state.pid, state.cursor]);
  state.pins.push(hash([state.pins.at(-1), kind, ids, state.snapshot]));
  state.boundaries.push(Object.freeze({ kind, events: Object.freeze(ids) }));
}

function build({ policy, receiver, events = [], boundaries = null }) {
  const state = empty(policy, receiver);
  const index = indexEvents(events);
  boundaries ??= [];
  check(Array.isArray(boundaries) && boundaries.length <= index.size, 'Invalid journal boundaries');
  for (const group of boundaries) {
    check(shape(group, ['kind', 'events']) && ['commit', 'gap'].includes(group.kind) &&
      Array.isArray(group.events) && group.events.length && group.events.length <= index.size,
      'Invalid commit or gap');
    const rows = Array.from(group.events, id => {
      const row = index.get(id);
      check(index.delete(id), 'Missing or repeated journal event');
      return row;
    });
    // Stable sort by writer only. Never repair a reversed writer sequence.
    rows.sort((a, b) => a.agent < b.agent ? -1 : a.agent > b.agent ? 1 : 0);
    finish(state, group.kind, rows.map(row => append(state, row)));
  }
  check(!index.size, 'Journal does not cover every event');
  return state;
}

function literal(code, agent, atoms) {
  if (code & 0x8000) return { kind: 'retract', value: agent + ':' + (code & 0x7fff) };
  const atom = atoms[code & ~0x80];
  check(atom !== undefined, 'Invalid journal atom code');
  return { kind: 'assert', value: (code & 0x80 ? '!' : '') + atom };
}

// PWJ1 and PWB1 share the same row payloads.
function readRow(bytes, offset, decoder, state, agent) {
  check(offset + 4 <= bytes.length, 'Truncated journal row');
  const code = bytes.readUInt16BE(offset), length = bytes.readUInt16BE(offset + 2);
  const end = offset + 4 + length;
  check(length >= 1 && length <= 2048 && end <= bytes.length, 'Invalid journal evidence length');
  const evidence = decoder.decode(bytes.subarray(offset + 4, end));
  return [end, { evidence, ...literal(code, agent, state.atoms[agent]) }];
}

function missingRows(state, base, packet) {
  const rows = new Map();
  if (!packet.length) return { rows, snapshot: null };
  check(packet.length >= 69 && packet.subarray(0, 4).equals(Buffer.from('PWB1')) &&
    packet.subarray(4, 36).toString('hex') === state.pid, 'Unexpected packet or policy');
  const snapshot = packet.subarray(36, 68).toString('hex'), groups = packet[68];
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  let offset = 69, last = -1, total = 0, covered = 0;
  for (let i = 0; i < groups; i++) {
    check(offset + 5 <= packet.length, 'Truncated writer group');
    const slot = packet[offset++], agent = state.agents[slot];
    check(agent && slot > last, 'Invalid packet writer order');
    last = slot;
    const start = packet.readUInt16BE(offset);
    offset += 2;
    const tip = Object.hasOwn(base, agent) ? base[agent] : null;
    check(start === (tip?.[0] ?? 0), 'Different writer position');
    if (start) {
      check(offset + 34 <= packet.length && packet.subarray(offset, offset + 32).toString('hex') === tip[1],
        'Different writer tip');
      offset += 32;
      covered++;
    }
    const count = packet.readUInt16BE(offset);
    offset += 2;
    total += start + count;
    check(start + count > 0 && total <= MAX, 'Invalid packet group size');
    for (let seq = start + 1; seq <= start + count; seq++) {
      const [end, claim] = readRow(packet, offset, decoder, state, agent);
      rows.set(agent + ':' + seq, claim);
      offset = end;
    }
  }
  check(rows.size && covered === Object.keys(base).length && offset === packet.length,
    'Redundant, incomplete or trailing packet data');
  return { rows, snapshot };
}

function extend(previous, bytes, index, supplied = null) {
  const state = fork(previous);
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  let offset = HEADER, ids = [], last = -1;
  while (offset < bytes.length) {
    const control = bytes[offset++], slot = control & 31;
    const agent = state.agents[slot];
    check(agent && slot >= last && !(control & 0x20) && (!(control & GAP) || (control & END)),
      'Invalid journal control or writer order');
    const { seq, prev } = next(state, agent);
    if (index) {
      const id = agent + ':' + seq;
      if (supplied?.has(id)) {
        // The packet specifies each writer's starting tip. The checked
        // receiver supplies subsequent links as it replays the controls.
        ids.push(append(state, { agent, seq, prev, ...supplied.get(id) }));
        supplied.delete(id);
      } else {
        check(index.has(id), 'Missing cached journal event');
        ids.push(append(state, index.get(id)));
        index.delete(id);
      }
    } else {
      const [end, claim] = readRow(bytes, offset, decoder, state, agent);
      offset = end;
      ids.push(append(state, { agent, seq, prev, ...claim }));
    }
    last = slot;
    if (control & END) {
      finish(state, control & GAP ? 'gap' : 'commit', ids);
      ids = [];
      last = -1;
    }
  }
  check(!ids.length && !index?.size && !supplied?.size, 'Unfinished group or unused cache events');
  return state;
}

function encodeRow(state, event, flags, cached) {
  const control = flags | state.agents.indexOf(event.agent);
  if (cached) return Buffer.from([control]);
  const { agent, kind, value, evidence } = event;
  const code = kind === 'retract' ? 0x8000 | Number(value.split(':')[1]) :
    state.atoms[agent].indexOf(value.replace(/^!/, '')) | (value.startsWith('!') ? 0x80 : 0);
  const length = Buffer.byteLength(evidence);
  const row = Buffer.alloc(5 + length);
  row[0] = control;
  row.writeUInt16BE(code, 1);
  row.writeUInt16BE(length, 3);
  row.write(evidence, 5);
  return row;
}

function position(state, since) {
  const index = since === null ? 0 : state.pins.lastIndexOf(since);
  check(index >= 0, 'Unknown journal pin');
  return index;
}

// A misspelled cache flag or a positional pin must never silently export
// the entire history with evidence. Read only explicit, supported fields.
function options(input, keys) {
  check(input && typeof input === 'object' &&
    [Object.prototype, null].includes(Object.getPrototypeOf(input)), 'Expected journal options');
  const result = Object.create(null);
  for (const key of Reflect.ownKeys(input)) {
    const field = Object.getOwnPropertyDescriptor(input, key);
    check(keys.includes(key) && field.value !== undefined, 'Unexpected journal option');
    result[key] = field.value;
  }
  return result;
}

export class Journal {
  #state;

  static isJournal(value) {
    return value instanceof Journal && #state in value && Object.getPrototypeOf(value) === Journal.prototype;
  }

  constructor(options, mode = null) {
    const state = mode === CONTINUE ? options : build(options);
    Object.freeze(state.events);
    Object.freeze(state.boundaries);
    Object.freeze(state.pins);
    this.#state = state;
    Object.freeze(this);
  }

  get receiver() { return this.#state.receiver; }
  get policy() { return structuredClone(this.#state.policy); }
  get policyId() { return this.#state.pid; }
  get events() { return this.#state.events; }
  get boundaries() { return this.#state.boundaries; }
  get pins() { return this.#state.pins; }
  get pin() { return this.pins.at(-1); }
  get snapshot() { return this.#state.snapshot; }

  update(input) {
    check(arguments.length <= 1, 'Expected one journal options object');
    const { since = null, cached = false } = options(arguments.length ? input : {}, ['since', 'cached']);
    check(typeof cached === 'boolean', 'Invalid journal mode');
    const state = this.#state;
    const start = position(state, since);
    const chunks = [cached ? CACHED : INLINE, Buffer.from(state.pins[start], 'hex')];
    // Short updates and exact retries need only visit the requested suffix.
    let event = 0;
    if (start) {
      event = state.events.length;
      for (let i = start; i < state.boundaries.length; i++) {
        event -= state.boundaries[i].events.length;
      }
    }
    for (let i = start; i < state.boundaries.length; i++) {
      const group = state.boundaries[i], count = group.events.length;
      const end = group.kind === 'gap' ? END | GAP : END;
      for (let j = 0; j < count; j++) {
        chunks.push(encodeRow(state, state.events[event++], j + 1 === count ? end : 0, cached));
      }
    }
    return Buffer.concat(chunks);
  }

  /** Return a new journal only after verifying the independently supplied target. */
  apply(data, input) {
    const { target, cache = null } = options(input, ['target', 'cache']);
    check(data instanceof Uint8Array && data.length >= HEADER && data.length <= 8 * 1024 * 1024,
      'Expected a bounded journal update');
    const bytes = Buffer.from(data);
    const magic = bytes.subarray(0, 4), cached = magic.equals(CACHED);
    check((cached || magic.equals(INLINE)) && cached === (cache !== null), 'Journal mode mismatch');
    const base = bytes.subarray(4, HEADER).toString('hex');
    check(typeof target === 'string' && /^[0-9a-f]{64}$/.test(target), 'Invalid journal target');
    check(base === this.pin || target === this.pin, 'Journal base mismatch');
    const retry = target === this.pin;
    let index = null;
    if (cached) {
      index = Journal.isJournal(cache)
        ? checkedSuffix(this.#state, cache.#state, retry ? 0 : bytes.length - HEADER)
        : remainingCache(cache, this.events);
    }
    if (retry) {
      // A lost reply may repeat a previous suffix. Verify its exact canonical
      // bytes, including all group endings, even though nothing would change.
      check(!index?.size && this.update({ since: base, cached }).equals(bytes),
        'Invalid journal retry');
      return this;
    }
    const result = extend(this.#state, bytes, index);
    check(result.pins.at(-1) === target, 'Journal target mismatch');
    return new Journal(result, CONTINUE);
  }

  /** Offer only local writer tips ahead of this receiver's verified opening. */
  inventory(local) {
    check(arguments.length === 1 && Journal.isJournal(local), 'Expected a checked local journal');
    return Buffer.from(encode(advances(this.#state, local.#state)));
  }

  /** Send PWC1 with the missing PWB1 evidence, or an empty suffix when complete. */
  supply(opening, request) {
    check(arguments.length === 2 && Journal.isJournal(opening) && opening.#state.pid === this.#state.pid &&
      request instanceof Uint8Array && request.length <= 8192, 'Expected a checked opening and inventory');
    const frame = this.update({ since: opening.pin, cached: true });
    const bytes = Buffer.from(request), extra = JSON.parse(bytes.toString('utf8'));
    check(extra && typeof extra === 'object' && !Array.isArray(extra), 'Expected an inventory');
    const base = { ...opening.#state.cursor }, end = this.#state.cursor;
    for (const [agent, tip] of Object.entries(extra)) {
      const start = Object.hasOwn(base, agent) ? base[agent][0] : 0;
      check(Object.hasOwn(end, agent) && Array.isArray(tip) && tip.length === 2 &&
        Number.isInteger(tip[0]) && tip[0] > start && tip[0] <= end[agent][0] &&
        typeof tip[1] === 'string', 'Expected an advancing writer tip');
      base[agent] = tip;
    }
    check(Buffer.from(encode(extra)).equals(bytes), 'Expected canonical inventory bytes');
    return { frame, suffix: evidencePacket(this.#state, base) };
  }

  /** Check both messages together. Retain the original local snapshot for retries. */
  applyPartial(frame, input) {
    const { local, suffix, target } = options(input, ['local', 'suffix', 'target']);
    check(arguments.length === 2 && Journal.isJournal(local) &&
      frame instanceof Uint8Array && frame.length >= HEADER && frame.length <= HEADER + MAX &&
      suffix instanceof Uint8Array && suffix.length <= 8 * 1024 * 1024,
      'Expected a checked local journal, PWC1 update and bounded evidence suffix');
    const bytes = Buffer.from(frame), packet = Buffer.from(suffix);
    const since = bytes.subarray(4, HEADER).toString('hex');
    check(bytes.subarray(0, 4).equals(CACHED) && typeof target === 'string' &&
      /^[0-9a-f]{64}$/.test(target), 'Expected a cached update and trusted target');
    const state = this.#state;
    if (target === this.pin) {
      check(this.update({ since, cached: true }).equals(bytes), 'Invalid journal retry');
      const base = retryBase(state, local.#state, bytes.length - HEADER);
      check(evidencePacket(state, base).equals(packet), 'Retry evidence differs');
      return this;
    }
    check(since === this.pin, 'Journal base mismatch');
    const index = new Map();
    const base = { ...state.cursor, ...advances(state, local.#state, index) };
    const { rows, snapshot } = missingRows(state, base, packet);
    check(index.size + rows.size === bytes.length - HEADER, 'Incorrect evidence count');
    const result = extend(state, bytes, index, rows);
    check(snapshot === null || result.snapshot === snapshot, 'Incorrect packet snapshot');
    check(result.pins.at(-1) === target, 'Journal target mismatch');
    return new Journal(result, CONTINUE);
  }

  visibility(goal, input = {}) {
    const { since = null } = options(input, ['since']);
    const state = this.#state;
    const start = position(state, since);
    const opening = {};
    let n = 0;
    for (const group of state.boundaries.slice(0, start)) n += group.events.length;
    for (let i = 0; i < n; i++) opening[state.events[i].agent] = state.tips[i];
    return traceVisibility({
      policy: state.policy, events: state.events, goal, opening,
      before_snapshot: hash([state.pid, opening]), after_snapshot: state.snapshot,
      boundaries: state.boundaries.slice(start),
    });
  }
}
