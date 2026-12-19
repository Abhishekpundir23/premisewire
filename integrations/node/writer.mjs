/** Single-source PremiseWire v1 producer. The host pins the policy and permissions. */
import { createHash } from 'node:crypto';

const FORK = Symbol();
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const ATOM = /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/;
const FORBIDDEN = /[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/u;

// The event fields below are inserted in canonical (ASCII key) order.
// The only other object hashed is a cursor with at most one key.
function hash(value) {
  return createHash('sha256').update(JSON.stringify(value), 'utf8').digest('hex');
}

function u16(value) {
  const bytes = Buffer.alloc(2);
  bytes.writeUInt16BE(value);
  return bytes;
}

export class Writer {
  #policy;
  #agent;
  #agentIndex;
  #codes = new Map();
  #events = [];
  #tips = [];
  #active = new Set();

  constructor(options, mode = null) {
    if (mode === FORK) {
      // Codes never change after construction. Existing event rows are frozen.
      this.#policy = options.#policy;
      this.#agent = options.#agent;
      this.#agentIndex = options.#agentIndex;
      this.#codes = options.#codes;
      this.#events = options.#events.slice();
      this.#tips = options.#tips.slice();
      this.#active = new Set(options.#active);
      return;
    }
    const { policy, agent, sources } = options;
    if (typeof policy !== 'string' || !/^[0-9a-f]{64}$/.test(policy)) {
      throw new TypeError('Expected the pinned SHA-256 policy ID');
    }
    if (!sources || typeof sources !== 'object' || Array.isArray(sources)) {
      throw new TypeError('Expected the complete policy sources mapping');
    }
    // Names and atoms are ASCII. Pin their indexes before the caller can mutate sources.
    const names = Object.keys(sources).sort();
    if (!names.includes(agent) || names.length > 32 || names.some(name => !NAME.test(name))) {
      throw new TypeError('Expected a declared source');
    }
    const inputs = new Set();
    for (const name of names) {
      const atoms = sources[name];
      if (!Array.isArray(atoms) || atoms.length < 1 || atoms.length > 128 ||
          new Set(atoms).size !== atoms.length ||
          !Array.from(atoms).every(a => typeof a === 'string' && a.length <= 64 && ATOM.test(a))) {
        throw new TypeError('Expected distinct declared input atoms');
      }
      for (const atom of atoms) inputs.add(atom);
    }
    if (inputs.size > 128) throw new TypeError('Too many input atoms');
    this.#policy = policy;
    this.#agent = agent;
    this.#agentIndex = names.indexOf(agent);
    [...sources[agent]].sort().forEach((atom, index) => {
      this.#codes.set(atom, index);
      this.#codes.set('!' + atom, index | 0x80);
    });
  }

  /** Append independently from this checkpoint without replaying old evidence. */
  fork() {
    return new Writer(this, FORK);
  }

  assert(literal, evidence) {
    if (!this.#codes.has(literal)) {
      throw new TypeError('Literal outside writer permissions');
    }
    const id = this.#append('assert', literal, evidence);
    this.#active.add(id);
    return id;
  }

  retract(id, evidence) {
    if (!this.#active.has(id)) throw new TypeError('Expected an active local assertion');
    const event = this.#append('retract', id, evidence);
    this.#active.delete(id);
    return event;
  }

  #append(kind, value, evidence) {
    if (this.#events.length >= 2048) throw new RangeError('Event limit reached');
    if (typeof evidence !== 'string' || evidence.length > 1024 || !evidence.isWellFormed() ||
        !/\P{White_Space}/u.test(evidence) || FORBIDDEN.test(evidence) ||
        [...evidence].length > 512) {
      throw new TypeError('Expected 1–512 nonblank Unicode characters without control codes');
    }
    const agent = this.#agent;
    const seq = this.#events.length + 1;
    const prev = this.#tips.at(-1) ?? this.#policy;
    const row = Object.freeze({ agent, evidence, kind, prev, seq, value });
    this.#tips.push(hash(row));
    this.#events.push(row);
    return agent + ':' + seq;
  }

  cursor() {
    const n = this.#tips.length;
    return n ? { [this.#agent]: [n, this.#tips[n - 1]] } : {};
  }

  packet(since = {}) {
    if (!since || typeof since !== 'object' || Array.isArray(since)) {
      throw new TypeError('Expected a cursor object');
    }
    const keys = Object.keys(since);
    let start = 0;
    let base = {};
    if (keys.length) {
      const tip = since[this.#agent];
      if (keys.length !== 1 || keys[0] !== this.#agent || !Array.isArray(tip) ||
          tip.length !== 2 || !Number.isInteger(tip[0]) || tip[0] < 1 ||
          tip[0] > this.#tips.length || tip[1] !== this.#tips[tip[0] - 1]) {
        throw new TypeError('Expected a matching single-source prefix');
      }
      start = tip[0];
      base = { [this.#agent]: [start, this.#tips[start - 1]] };
    }
    return {
      format: 'premisewire/1',
      policy: this.#policy,
      base,
      events: this.#events.slice(start),
      digest: hash([this.#policy, this.cursor()]),
    };
  }

  /** Return one PWB1 binary frame. The receiver uses the same pinned policy. */
  binary(since = {}) {
    const { base, events, digest } = this.packet(since);
    const prefix = Object.hasOwn(base, this.#agent) ? base[this.#agent] : null;
    const group = Boolean(prefix || events.length);
    const chunks = [
      Buffer.from('PWB1'), Buffer.from(this.#policy, 'hex'),
      Buffer.from(digest, 'hex'), Buffer.from([group ? 1 : 0]),
    ];
    if (!group) return Buffer.concat(chunks);

    chunks.push(Buffer.from([this.#agentIndex]), u16(prefix ? prefix[0] : 0));
    if (prefix) chunks.push(Buffer.from(prefix[1], 'hex'));
    chunks.push(u16(events.length));
    for (const { kind, value, evidence } of events) {
      const code = kind === 'retract'
        ? 0x8000 | Number(value.split(':')[1])
        : this.#codes.get(value);
      const bytes = Buffer.from(evidence, 'utf8');
      chunks.push(u16(code), u16(bytes.length), bytes);
    }
    return Buffer.concat(chunks);
  }
}
