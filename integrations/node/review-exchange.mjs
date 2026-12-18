/** Offer a review to a separate desk and answer its live confirmation probe. */
import { createHash } from 'node:crypto';
import { encodeChallenge } from './challenge.mjs';
import { _checkedReport } from './review-refs.mjs';

const offerFormat = 'premisewire/review-offer/1';
const identity = ['sender', 'recipient', 'task', 'caseId', 'reviewer'];
const route = [...identity, 'expected', 'database', 'feed', 'pending', 'packets'];
const name = value => typeof value === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(value);
const pin = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const hash = value => createHash('sha256').update(encodeChallenge(value)).digest('hex');
const unavailable = () => new Error('Review unavailable. Ask the host to refresh the review.');

function exact(value, keys) {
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

function decode(wire) {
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

function source(request, slots, host) {
  if (!exact(host, route)) throw unavailable();
  checkRoute(request, host);
  const { sender, recipient, task, ...local } = host;
  const { pending, verified, values } = _checkedReport(slots, local);
  // The desks must agree on the entire review, but issue unrelated random
  // tickets. Only the producer's offer ID binds those private local tickets.
  const review = hash(['premisewire/review-agreement/1', sender, recipient, task, request,
    local.caseId, local.reviewer, local.expected, pending.map(row => row.id), verified, values]);
  return { id: hash(['premisewire/review-source/1', review, pending]), review };
}

/** Host picks the route, required fields and envelope before any peer input. */
export function offerReview(request, slots, host, encoding = 'json') {
  try {
    if (encoding !== 'json' && encoding !== 'a2a') throw unavailable();
    const { id } = source(request, slots, host);
    const data = { format: offerFormat, id };
    if (encoding === 'json') return data;
    return { artifactId: id, parts: [{ data, mediaType: 'application/json' }] };
  } catch {
    throw unavailable();
  }
}

/** Recheck all source tickets, grants and evidence on every authenticated probe. */
export function confirmReview(request, probe, slots, host) {
  try {
    const packet = decode(probe);
    if (!exact(packet, ['format', 'nonce', 'id']) ||
        packet.format !== 'premisewire/review-probe/1' ||
        !pin(packet.id) || !pin(packet.nonce)) throw unavailable();
    const { id, review } = source(request, slots, host);
    if (packet.id !== id) throw unavailable();
    return { format: 'premisewire/review-confirmation/1', nonce: packet.nonce, id, review };
  } catch {
    throw unavailable();
  }
}

function identifier(offer, encoding) {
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

/** Withdraw the original host-pinned offer even after its source has changed. */
export function withdrawReviewOffer(offer, encoding = 'json') {
  try {
    return { format: 'premisewire/review-withdrawal/1', id: identifier(offer, encoding) };
  } catch {
    throw unavailable();
  }
}

/** Check where the recipient applied the withdrawal, even if the source desk is offline. */
export function verifyReviewWithdrawal(request, offer, ack, host, encoding = 'json') {
  try {
    if (!exact(host, route) && !exact(host, identity)) throw unavailable();
    checkRoute(request, host);
    const { sender, recipient, task, caseId, reviewer } = host;
    const scope = hash(['premisewire/review-route/1', sender, recipient, task, caseId, reviewer]);
    const format = 'premisewire/review-withdrawn/1';
    const id = hash([format, request, scope, identifier(offer, encoding)]);
    const reply = decode(ack);
    if (!exact(reply, ['format', 'id']) || reply.format !== format || reply.id !== id) {
      throw unavailable();
    }
    return true;
  } catch {
    throw unavailable();
  }
}

/** Match a reply from the authenticated recipient to the original saved offer. */
export function verifyReviewReceipt(offer, receipt, encoding = 'json') {
  try {
    const id = identifier(offer, encoding);
    const reply = decode(receipt);
    if (!exact(reply, ['format', 'id']) || reply.format !== 'premisewire/review-received/1' ||
        reply.id !== id) throw unavailable();
    return true;
  } catch {
    throw unavailable();
  }
}
