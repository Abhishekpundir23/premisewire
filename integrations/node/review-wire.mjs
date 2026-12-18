/** Internal wire checks and agreement shared by both review desks. */
import { createHash } from 'node:crypto';
import { encodeChallenge } from './challenge.mjs';
import { _checkedReport } from './review-refs.mjs';

export const offerFormat = 'premisewire/review-offer/1';
export const identity = Object.freeze(['sender', 'recipient', 'task', 'caseId', 'reviewer']);
export const route = Object.freeze([...identity, 'expected', 'database', 'feed', 'pending', 'packets']);
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
export const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
export const hash = value => createHash('sha256').update(encodeChallenge(value)).digest('hex');
export const unavailable = () => new Error('Review unavailable. Ask the host to refresh the review.');

export function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(key => {
      const field = Object.getOwnPropertyDescriptor(value, key);
      return field?.enumerable && Object.hasOwn(field, 'value');
    });
}

// Count object member separators outside JSON strings. Re-encoding may change
// spacing, escapes and order, but only duplicate keys can lower this count.
function members(text) {
  return text.match(/"(?:[^"\\]|\\.)*"|:/g)?.filter(token => token === ':').length ?? 0;
}

export function decode(wire) {
  if (typeof wire !== 'string' && !(wire instanceof Uint8Array)) return wire;
  if (Buffer.byteLength(wire) > 4096) throw unavailable();
  const text = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  const value = JSON.parse(text);
  if (members(text) !== members(encodeChallenge(value))) throw unavailable();
  return value;
}

function checkRoute(request, { sender, recipient, task, caseId, reviewer }) {
  if (![sender, recipient, caseId, reviewer, request].every(name) || sender === recipient ||
      typeof task !== 'string' || !/^[a-zA-Z0-9_.:-]{1,128}$/.test(task)) throw unavailable();
}

export function agreement(request, slots, host) {
  if (!exact(host, route)) throw unavailable();
  checkRoute(request, host);
  const { sender, recipient, task, ...local } = host;
  const { pending, verified, values } = _checkedReport(slots, local);
  // The desks must agree on the entire review, but issue unrelated random
  // tickets. Only the producer's offer ID binds those private local tickets.
  const review = hash(['premisewire/review-agreement/1', sender, recipient, task, request,
    local.caseId, local.reviewer, local.expected, pending.map(row => row.id), verified, values]);
  return { review, pending, values };
}

export function identifier(offer, encoding) {
  const packet = decode(offer);
  let data = packet;
  if (encoding === 'a2a') {
    if (!exact(packet, ['artifactId', 'parts']) || !pin(packet.artifactId)) throw unavailable();
    const { parts } = packet;
    if (!Array.isArray(parts) || parts.length !== 1 || Reflect.ownKeys(parts).length !== 2) {
      throw unavailable();
    }
    const part = Object.getOwnPropertyDescriptor(parts, 0)?.value;
    if (!exact(part, ['data', 'mediaType']) || part.mediaType !== 'application/json') {
      throw unavailable();
    }
    data = part.data;
  } else if (encoding !== 'json') throw unavailable();
  if (!exact(data, ['format', 'id']) || data.format !== offerFormat || !pin(data.id) ||
      (encoding === 'a2a' && data.id !== packet.artifactId)) throw unavailable();
  return data.id;
}

export function routeScope(request, host) {
  checkRoute(request, host);
  const { sender, recipient, task, caseId, reviewer } = host;
  return hash(['premisewire/review-route/1', sender, recipient, task, caseId, reviewer]);
}

export function withdrawalAck(request, scope, offerId) {
  const format = 'premisewire/review-withdrawn/1';
  return { format, id: hash([format, request, scope, offerId]) };
}
