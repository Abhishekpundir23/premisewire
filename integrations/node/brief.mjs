/** Present a checked current decision and compare an optional untrusted proposal. */
import { createHash } from 'node:crypto';
import { assessAcceptance } from './temporal.mjs';

const CLAIM = 'premisewire/claim/1';
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const DIGEST = /^[0-9a-f]{64}$/;
const DECISIONS = new Set(['rely', 'refresh', 'reject', 'wait', 'abstain']);
const MAX_TRACE = 8 * 1024 * 1024;

// Read each incoming byte view once. Subsequent checks and extraction use the
// same immutable text. Preserve a byte order mark so canonical checks reject it.
function readWire(value, limit) {
  if (!(typeof value === 'string' || value instanceof Uint8Array) || Buffer.byteLength(value) > limit) {
    throw new TypeError('Expected bounded UTF-8 wire data');
  }
  if (typeof value === 'string') return value;
  return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(value);
}

function canonical(value) {
  // These schemas contain only ASCII keys, identifiers and safe integers.
  return JSON.stringify(value, (_, item) => {
    if (item === null || typeof item !== 'object' || Array.isArray(item)) return item;
    return Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]));
  });
}

function explain(now) {
  if (now.decision === 'rely') {
    return 'The recommendation is supported by the same evidence as at acceptance.';
  }
  if (now.decision === 'refresh') {
    return 'The recommendation is supported on different evidence. Request a new citation.';
  }
  if (now.decision === 'wait') {
    return now.availability === 'authority_unreachable' ?
      'The authority could not be reached. Wait for a current publication.' :
      'Required evidence is unavailable. Wait for the missing inputs.';
  }
  if (now.status === 'refuted') return 'The evidence refutes the recommendation.';
  if (now.status === 'unknown') return 'The evidence leaves the recommendation unresolved.';
  if (now.status === 'conflict') return 'The evidence both supports and refutes the recommendation.';
  throw new Error('Unexpected assessment status');
}

function compare(proposal, claim) {
  if (proposal === null) return { differences: [], outcome: 'absent' };
  const invalid = { differences: [], outcome: 'invalid' };
  let text, candidate;
  try {
    const raw = readWire(proposal, 512);
    text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
    candidate = JSON.parse(text);
  } catch {
    return invalid;
  }
  const fields = Object.keys(claim).sort();
  if (candidate === null || typeof candidate !== 'object' || Array.isArray(candidate) ||
      Object.keys(candidate).length !== fields.length ||
      !fields.every(key => Object.hasOwn(candidate, key)) ||
      candidate.format !== CLAIM || !['now', 'at_acceptance'].includes(candidate.time) ||
      !DECISIONS.has(candidate.decision) ||
      ![candidate.node, candidate.request].every(v => typeof v === 'string' && NAME.test(v)) ||
      !(candidate.revision === null ||
        (Number.isSafeInteger(candidate.revision) && candidate.revision >= 1)) ||
      typeof candidate.citation !== 'string' || !DIGEST.test(candidate.citation) ||
      canonical(candidate) !== text) return invalid;
  const differences = fields.filter(key => candidate[key] !== claim[key]);
  return { differences, outcome: differences.length ? 'mismatch' : 'matched' };
}

/** The host authenticates the archive and the latest read, and checks writer continuity. */
export function presentAcceptance(
  wire, reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision, latestTraceWire, latestPin, latestRevision,
  proposal = null
) {
  const record = readWire(wire, 2048);
  const assessment = assessAcceptance(
    record, readWire(reviewTraceWire, MAX_TRACE), readWire(acceptedTraceWire, MAX_TRACE),
    beforePin, reviewedPin, acceptedPin, node, request, authority, destination, revision,
    latestTraceWire === null ? null : readWire(latestTraceWire, MAX_TRACE), latestPin, latestRevision
  );
  const basis = canonical([CLAIM, JSON.parse(record).id, assessment]);
  const claim = {
    citation: createHash('sha256').update(basis).digest('hex'),
    decision: assessment.now.decision,
    format: CLAIM,
    node,
    request,
    revision: assessment.now.revision,
    time: 'now',
  };
  return {
    assessment,
    claim,
    comparison: compare(proposal, claim),
    explanation: explain(assessment.now),
    format: 'premisewire/brief/1',
  };
}
