/** Experiment only. Combine normal cursor JSON, PWB1 event packets and PWC1 saves. */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { Journal } from '../../integrations/node/journal.mjs';
import { Writer } from '../../integrations/node/writer.mjs';

const MAX = 2048, HEADER = 69;
const hash = row => createHash('sha256').update(encode(row)).digest('hex');
const tip = chain => [chain.length, hash(chain.at(-1))];
const encodeCursor = extra => Buffer.from(encode(Object.fromEntries(extra)));

function check(ok, reason) {
  if (!ok) throw new Error(reason);
}

function samePolicy(a, b) {
  check(Journal.isJournal(a) && Journal.isJournal(b) && a.policyId === b.policyId,
    'Expected two checked journals under one policy');
}

function chains(events) {
  const result = new Map();
  for (const row of events) {
    if (!result.has(row.agent)) result.set(row.agent, []);
    result.get(row.agent).push(row);
  }
  return result;
}

// These are already checked, ordered chains. Compare even the writers whose
// local copy is shorter and therefore contributes nothing to the request.
function merge(events, local) {
  const base = chains(events), extra = new Map();
  for (const [agent, rows] of chains(local.events)) {
    const known = base.get(agent) ?? [];
    const i = Math.min(rows.length, known.length) - 1;
    check(i < 0 || hash(known[i]) === hash(rows[i]), 'Competing local prefix');
    if (rows.length > known.length) {
      base.set(agent, rows);
      extra.set(agent, tip(rows));
    }
  }
  const count = [...base.values()].reduce((n, rows) => n + rows.length, 0);
  check(count <= MAX, 'Merged history exceeds the event limit');
  return { base, extra, count };
}

export function inventory(opening, local) {
  samePolicy(opening, local);
  return encodeCursor(merge(opening.events, local).extra);
}

/** Lower bound on first-delivery payload savings, conditional on acceptance. */
export function estimate(opening, local) {
  samePolicy(opening, local);
  const { base, extra } = merge(opening.events, local);
  const request = encodeCursor(extra);
  const counts = new Map(opening.events.map(row => [row.agent, row.seq]));
  const overhead = HEADER + 32 * base.size + 5 * Object.keys(opening.policy.sources).length;
  let minimum = -request.length - overhead;
  for (const row of local.events) {
    if (row.seq > (counts.get(row.agent) ?? 0)) minimum += 4 + Buffer.byteLength(row.evidence);
  }
  return { request, minimum };
}

export function send(opening, closing, request) {
  samePolicy(opening, closing);
  const frame = closing.update({ since: opening.pin, cached: true });
  check(Buffer.isBuffer(request) && request.length <= 8192, 'Expected a bounded inventory');
  const cursor = JSON.parse(request.toString('utf8'));
  check(cursor && typeof cursor === 'object' && !Array.isArray(cursor), 'Expected an inventory');
  const base = new Map([...chains(opening.events)].map(([agent, rows]) => [agent, tip(rows)]));
  const full = chains(closing.events);
  for (const [agent, value] of Object.entries(cursor)) {
    check(full.has(agent) && Array.isArray(value) && value.length === 2 &&
      Number.isInteger(value[0]) && value[0] > (base.get(agent)?.[0] ?? 0) &&
      value[0] <= full.get(agent).length && value[1] === hash(full.get(agent)[value[0] - 1]),
      'Invalid writer advance');
    base.set(agent, value);
  }
  check(Buffer.from(encode(cursor)).equals(request), 'Expected canonical inventory bytes');
  if ([...full].every(([agent, rows]) => base.get(agent)?.[0] === rows.length)) {
    return { frame, suffix: Buffer.alloc(0) };
  }

  // Each single-source Writer already encodes one canonical PWB1 group,
  // including its global writer index. Use the complete closing snapshot.
  const { sources } = closing.policy;
  const parts = [Buffer.from('PWB1'), Buffer.from(closing.policyId, 'hex'),
    Buffer.from(closing.snapshot, 'hex'), Buffer.from([full.size])];
  for (const agent of [...full.keys()].sort()) {
    const writer = new Writer({ policy: closing.policyId, sources, agent });
    for (const row of full.get(agent)) writer[row.kind](row.value, row.evidence);
    const since = base.has(agent) ? { [agent]: base.get(agent) } : {};
    parts.push(writer.binary(since).subarray(HEADER));
  }
  return { frame, suffix: Buffer.concat(parts) };
}

function unpack(suffix, opening, base) {
  let offset = 0;
  function take(n) {
    check(offset + n <= suffix.length, 'Truncated PWB1');
    const bytes = suffix.subarray(offset, offset + n);
    offset += n;
    return bytes;
  }
  const u16 = () => take(2).readUInt16BE();
  check(take(4).equals(Buffer.from('PWB1')) && take(32).toString('hex') === opening.policyId,
    'Unexpected packet or policy');
  const snapshot = take(32).toString('hex'), groups = take(1)[0];
  const { sources } = opening.policy, writers = Object.keys(sources).sort();
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  let last = -1, total = 0, added = 0;
  for (let i = 0; i < groups; ++i) {
    const index = take(1)[0], agent = writers[index];
    check(agent && index > last, 'Invalid PWB1 writer order');
    last = index;
    const rows = base.get(agent) ?? [], start = u16();
    check(start === rows.length, 'Different PWB1 starting position');
    let prev = opening.policyId;
    if (start) {
      prev = take(32).toString('hex');
      check(prev === hash(rows.at(-1)), 'Different PWB1 starting tip');
    }
    const count = u16(), atoms = sources[agent].toSorted();
    total += start + count;
    added += count;
    check(start + count > 0 && total <= MAX, 'Invalid PWB1 group size');
    for (let seq = start + 1; seq <= start + count; ++seq) {
      const code = u16(), length = u16();
      check(length >= 1 && length <= 2048, 'Invalid PWB1 evidence length');
      const evidence = decoder.decode(take(length));
      const retract = Boolean(code & 0x8000);
      check(retract || (code & ~0x80) < atoms.length, 'Invalid PWB1 atom');
      const value = retract ? agent + ':' + (code & 0x7fff) :
        (code & 0x80 ? '!' : '') + atoms[code & ~0x80];
      const row = { agent, seq, kind: retract ? 'retract' : 'assert', value, evidence, prev };
      rows.push(row);
      prev = hash(row);
    }
    base.set(agent, rows);
  }
  check(added && groups === base.size && offset === suffix.length,
    'Redundant, incomplete or trailing PWB1 data');
  return snapshot;
}

export function receive(opening, local, frame, suffix, target) {
  samePolicy(opening, local);
  check(Buffer.isBuffer(frame) && frame.length >= 36 && frame.length <= 36 + MAX &&
    frame.subarray(0, 4).equals(Buffer.from('PWC1')), 'Expected a PWC1 frame');
  check(Buffer.isBuffer(suffix) && suffix.length <= 8 * 1024 * 1024, 'Expected a bounded suffix');

  // After a lost reply the receiver may already be at target. Reconstruct the
  // original inventory from the stated base and the original local snapshot.
  const since = frame.subarray(4, 36).toString('hex');
  const index = opening.pins.lastIndexOf(since);
  check(index >= 0 && (opening.pin === since || opening.pin === target), 'Invalid opening pin');
  let n = opening.events.length;
  for (const group of opening.boundaries.slice(index)) n -= group.events.length;
  const { base, count } = merge(opening.events.slice(0, n), local);
  if (!suffix.length && count === local.events.length) {
    return opening.apply(frame, { target, cache: local });
  }
  const snapshot = suffix.length ? unpack(suffix, opening, base) : null;
  // Normal PWC1 verification checks the exact events, withdrawals, publication
  // boundaries, retry bytes and independently supplied destination pin.
  const result = opening.apply(frame, { target, cache: [...base.values()].flat() });
  check(snapshot === null || result.snapshot === snapshot, 'PWB1 digest mismatch');
  return result;
}

function exchange(row) {
  const { policy, receiver, local_receiver, opening_pin, local_pin, target } = row;
  const read = key => {
    const bytes = Buffer.from(row[key], 'hex');
    check(bytes.toString('hex') === row[key], 'Invalid fixture hex');
    return bytes;
  };
  const root = new Journal({ policy, receiver });
  const opening = root.apply(read('opening'), { target: opening_pin });
  const closing = root.apply(read('closing'), { target });
  const archive = new Journal({ policy, receiver: local_receiver });
  const local = archive.apply(read('local'), { target: local_pin });
  const { request, minimum } = estimate(opening, local);
  check(request.equals(read('request')), 'Inventory differs');
  const { frame, suffix } = send(opening, closing, read('request'));
  check(frame.equals(read('frame')) && suffix.equals(read('suffix')), 'Response differs');
  const result = receive(opening, local, read('frame'), read('suffix'), target);
  check(receive(result, local, frame, suffix, target) === result, 'Retry changed the journal');
  const inline = result.update();
  check(inline.equals(read('closing')), 'Closing history differs');
  const hex = Object.fromEntries(Object.entries({ request, frame, suffix, inline })
    .map(([key, bytes]) => [key, bytes.toString('hex')]));
  return { ...hex, minimum };
}

if (import.meta.main ?? (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)) {
  process.stdout.write(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(exchange)));
}
