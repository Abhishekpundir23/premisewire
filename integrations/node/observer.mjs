/** Build and check an authorized GitHub run history without publishing to SQLite. */
import { createHash } from 'node:crypto';
import { challengeSeal, encodeChallenge } from './challenge.mjs';

const FORMAT = 'premisewire/run-feed/1';
const LIMIT = 8 * 1024 * 1024;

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

function compile(caseId, samples) {
  count(samples);
  if (samples[0] === null) throw new Error('Expected an opening capture');
  const history = [], pins = [], attempts = new Map();
  let last;
  for (const sample of samples) {
    if (sample !== null) {
      // Rebuild the receipt and validate the transition across any intervening outage.
      challengeSeal(last ?? sample, sample, caseId);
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
  const digest = createHash('sha256').update(encodeChallenge([FORMAT, caseId, pins])).digest('hex');
  return { case: caseId, digest, format: FORMAT, samples: history };
}

/** Use a trusted serial history and supply its digest to the receiver independently. */
export function buildRunFeed({ caseId, samples }) {
  count(samples);
  const feed = compile(caseId, JSON.parse(bounded(samples)));
  bounded(feed);
  return feed;
}

/** Return this prefix's head only. The publishing host checks for forks and delays. */
export function verifyRunFeed(wire, { caseId, expected }) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) || Buffer.byteLength(wire) > LIMIT) {
    throw new Error('Expected up to 8 MiB of UTF-8 JSON');
  }
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const data = JSON.parse(text);
  if (typeof expected !== 'string' || !/^[0-9a-f]{64}$/.test(expected) ||
      data?.digest !== expected || data.case !== caseId || data.format !== FORMAT) {
    throw new Error('Unexpected run feed format, case, or digest');
  }
  const feed = compile(caseId, data.samples);
  // Comparing the rebuilt bytes also excludes duplicate keys and redundant polls.
  if (feed.digest !== expected || bounded(feed) !== text) {
    throw new Error('Expected a canonical run feed matching the authorized history');
  }
  const latest = feed.samples.at(-1);
  return { case: caseId, revision: feed.samples.length,
    fingerprint: latest === null ? null : latest.fingerprint, digest: feed.digest };
}
