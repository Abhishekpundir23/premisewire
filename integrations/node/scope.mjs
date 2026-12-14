/** Resolve a bounded field selection against host-supplied CI evidence. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction } from 'node:util/types';
import { challengeSeal, encodeChallenge } from './challenge.mjs';

const fields = new Map([
  ['status', ['status']],
  ['receipt', ['receipt_current']],
  ['both', ['receipt_current', 'status']],
]);
const digest = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const sync = fn => typeof fn === 'function' && !isAsyncFunction(fn) && !isGeneratorFunction(fn);

export function scopeRequest(caseId, baseline, select) {
  if (typeof caseId !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(caseId)) {
    throw new Error('Invalid scope case ID');
  }
  if (!digest(baseline)) throw new Error('Invalid scope baseline');
  if (select !== 'clarify' && !fields.has(select)) throw new Error('Invalid scope selection');
  return { format: 'premisewire/scope/1', case: caseId, baseline, select };
}

function read(wire) {
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) || Buffer.byteLength(wire) > 1024) {
    throw new Error('Expected up to 1024 bytes of UTF-8 JSON');
  }
  // Retain a BOM so it cannot disappear during the canonical comparison.
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const text = raw.endsWith('\n') ? raw.slice(0, -1) : raw;
  const value = JSON.parse(text);
  const request = scopeRequest(value?.case, value?.baseline, value?.select);
  // Rebuilding the exact schema rejects extra, duplicate and alternate members.
  if (encodeChallenge(request) !== text) throw new Error('Expected a canonical scope request');
  return { request, hash: createHash('sha256').update(text).digest('hex') };
}

export function resolveScope(requestWire, { caseId, baseline, grant, load, latest }) {
  const { request, hash } = read(requestWire);
  if (request.case !== caseId || request.baseline !== baseline) {
    throw new Error('Scope request does not match the expected case and baseline');
  }
  if (grant !== 'none' && !fields.has(grant)) throw new Error('Invalid scope grant');
  if (!sync(load) || !sync(latest)) throw new Error('Expected synchronous evidence readers');
  const result = (outcome, answer = null) => ({
    format: 'premisewire/scope-result/1', case: caseId, request: hash, outcome, answer,
  });
  const { select } = request;
  if (select === 'clarify') return result('clarify');
  if (grant !== 'both' && grant !== select) return result('denied');

  const pair = load();
  if (!Array.isArray(pair) || pair.length !== 2) throw new Error('Expected two CI captures');
  // Validate and project a single snapshot of the host response.
  const [a, b] = structuredClone(pair);
  if (a?.fingerprint !== baseline) throw new Error('Unexpected baseline capture');
  const selected = fields.get(select);
  challengeSeal(a, b, caseId, selected); // Rebuild both captures and validate their order.
  const fingerprint = b.fingerprint;
  const answer = {};
  if (selected.includes('receipt_current')) {
    answer.receipt_current = encodeChallenge(a.receipt) === encodeChallenge(b.receipt);
  }
  if (selected.includes('status')) answer.status = b.status;

  // Keep only the validated scalar values across this last host callback.
  const head = latest();
  if (head === null) return result('unavailable');
  if (!digest(head)) throw new Error('Invalid latest capture fingerprint');
  return head === fingerprint ? result('answered', answer) : result('superseded');
}
