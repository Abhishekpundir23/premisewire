/** Build and check an authorized GitHub run history without publishing to SQLite. */
import { createHash } from 'node:crypto';
import { _checkObservation, encodeChallenge } from './challenge.mjs';

const FORMAT = 'premisewire/run-feed/1';
const DELTA = 'premisewire/run-delta/1';
const LIMIT = 8 * 1024 * 1024;
const isDigest = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);

function count(samples) {
  if (!Array.isArray(samples) || samples.length < 1 || samples.length > 256) {
    throw new Error('Expected 1 to 256 run samples');
  }
}

function bounded(value) {
  const text = encodeChallenge(value);
  if (Buffer.byteLength(text) >= LIMIT) throw new Error('Run feed with newline exceeds 8 MiB');
  return text;
}

function digestOf(caseId, pins) {
  return createHash('sha256').update(encodeChallenge([FORMAT, caseId, pins])).digest('hex');
}

function compile(caseId, samples, verifiedPrefix = 0) {
  count(samples);
  if (samples[0] === null) throw new Error('Expected an opening capture');
  const history = [], pins = [], attempts = new Map();
  let last;
  for (const [i, sample] of samples.entries()) {
    if (sample !== null) {
      // Only a private prefix parsed and verified in this call may skip receipt checks.
      // Always scan its job IDs and carry the last available capture across outages.
      if (i >= verifiedPrefix) _checkObservation(caseId, last, sample);
      for (const { id } of Object.values(sample.jobs)) {
        if (id === null) continue;
        if (attempts.has(id) && attempts.get(id) !== sample.attempt) {
          throw new Error('Reused a job ID from a different attempt');
        }
        attempts.set(id, sample.attempt);
      }
      last = sample;
    }
    const pin = sample === null ? null : sample.fingerprint;
    if (pins.at(-1) !== pin) {
      pins.push(pin);
      history.push(sample);
    }
  }
  return { case: caseId, digest: digestOf(caseId, pins), format: FORMAT, samples: history };
}

/** Use a trusted serial history and supply its digest to the receiver independently. */
export function buildRunFeed({ caseId, samples }) {
  count(samples);
  const feed = compile(caseId, JSON.parse(bounded(samples)));
  bounded(feed);
  return feed;
}

function wireText(wire) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) || Buffer.byteLength(wire) > LIMIT) {
    throw new Error('Expected up to 8 MiB of UTF-8 JSON');
  }
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  return raw.endsWith('\n') ? raw.slice(0, -1) : raw;
}

function packetText(value) {
  return typeof value === 'string' || value instanceof Uint8Array ? wireText(value) : bounded(value);
}

function checkedFeed(text, pin) {
  const data = JSON.parse(text);
  if (data?.format !== FORMAT || !isDigest(data.digest) ||
      (pin && (data.case !== pin.caseId || data.digest !== pin.expected))) {
    throw new Error('Unexpected run feed format, case, or digest');
  }
  const feed = compile(data.case, data.samples);
  // Comparing the rebuilt bytes also excludes duplicate keys and redundant polls.
  if (bounded(feed) !== text) {
    throw new Error('Expected a canonical run feed matching the authorized history');
  }
  return feed;
}

/** Return this prefix's head only. The publishing host checks for forks and delays. */
export function verifyRunFeed(wire, { caseId, expected }) {
  const feed = checkedFeed(wireText(wire), { caseId, expected });
  const latest = feed.samples.at(-1);
  return { case: caseId, revision: feed.samples.length,
    fingerprint: latest === null ? null : latest.fingerprint, digest: feed.digest };
}

function prefixHead(feed, revision) {
  if (!Number.isSafeInteger(revision) || revision < 1 || revision > feed.samples.length) {
    throw new Error('Expected a revision present in the supplied history');
  }
  const pins = feed.samples.slice(0, revision).map(sample => sample?.fingerprint ?? null);
  return { case: feed.case, revision, fingerprint: pins.at(-1), digest: digestOf(feed.case, pins) };
}

/** Rebuild one private snapshot and check every authorized review checkpoint against it. */
export function checkedReviewHistory(feed, { caseId, expected, openings }) {
  count(openings);
  const target = checkedFeed(packetText(feed), { caseId, expected });
  const prefixes = new Map();
  function prefix(revision) {
    if (!prefixes.has(revision)) prefixes.set(revision, prefixHead(target, revision));
    return prefixes.get(revision);
  }
  for (const { opening, id, seen } of openings) {
    const { revision } = opening;
    if (revision > target.samples.length || bounded(opening) !== bounded(prefix(revision))) {
      throw new Error(id ? `Invalid opening for review note ${id}` : 'Invalid review opening');
    }
    if (seen && seen.revision !== null && (seen.revision > target.samples.length ||
        prefix(seen.revision).digest !== seen.digest)) {
      throw new Error(`Invalid display history for review note ${id}`);
    }
  }
  return target.samples;
}

/** Send observations after a receiver checkpoint matching the trusted collector's history. */
export function buildFeedDelta(feed, { since }) {
  return _buildTransfer(feed, since, DELTA, 'samples', (_, samples) => samples);
}

/** Check the source history and acknowledgement before choosing a suffix encoding. */
export function _buildTransfer(feed, since, format, field, pack) {
  const target = checkedFeed(packetText(feed));
  const head = prefixHead(target, since?.revision);
  if (bounded(since) !== bounded(head)) throw new Error('Checkpoint differs from the source history');
  const prefix = target.samples.slice(0, head.revision);
  const packet = { format, case: target.case, offset: head.revision, base: head.digest,
    digest: target.digest, [field]: pack(prefix, target.samples.slice(head.revision)) };
  bounded(packet);
  return packet;
}

/** Ask the collector for the full feed if an acknowledged prefix is missing locally. */
export class NeedFullFeed extends Error {
  name = 'NeedFullFeed';
}

/** Rebuild the authorized target from a cached feed. A newer cache must agree on all overlap. */
export function restoreRunFeed(delta, options) {
  return _restoreTransfer(delta, options, DELTA, 'samples', (_, samples) => samples).target;
}

/** Both complete and compact suffixes must reconstruct the exact authorized history. */
export function _restoreTransfer(packet, { base, caseId, expected }, format, field, unpack) {
  const text = packetText(packet);
  const data = JSON.parse(text);
  if (data?.format !== format || typeof caseId !== 'string' ||
      !/^[a-z][a-z0-9_-]{0,47}$/.test(caseId) || data.case !== caseId ||
      !isDigest(data.base) || !isDigest(expected) || data.digest !== expected ||
      !Array.isArray(data[field]) || !Number.isSafeInteger(data.offset) ||
      data.offset < 1 || data.offset + data[field].length > 256 ||
      Object.keys(data).length !== 6 || bounded(data) !== text) {
    throw new Error('Unexpected run update or target digest');
  }
  if (base == null) throw new NeedFullFeed('Missing cached history');
  const cached = checkedFeed(packetText(base));
  if (cached.case !== caseId) throw new Error('Wrong case for cached history');
  if (cached.samples.length < data.offset) throw new NeedFullFeed('Cached history is behind');
  const head = prefixHead(cached, data.offset);
  if (head.digest !== data.base) throw new Error('Run update does not extend this cached prefix');
  // Recheck the splice, including jobs from earlier attempts and the last known
  // capture before an outage. Reject any duplicate polls removed by compilation.
  const prefix = cached.samples.slice(0, data.offset);
  // Do not expose the verified objects to the suffix decoder.
  const previous = prefix.findLast(sample => sample !== null);
  const suffix = unpack(structuredClone(previous), data[field]);
  const target = compile(caseId, prefix.concat(suffix), prefix.length);
  if (target.digest !== expected || target.samples.length !== data.offset + data[field].length) {
    throw new Error('Expected a canonical run update matching the authorized history');
  }
  bounded(target);
  for (let i = data.offset; i < Math.min(cached.samples.length, target.samples.length); i++) {
    if (cached.samples[i]?.fingerprint !== target.samples[i]?.fingerprint) {
      throw new Error('Conflicting cached run history');
    }
  }
  return { target, offset: data.offset };
}
