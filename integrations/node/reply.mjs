/** Check a delayed recommendation against independently pinned, ordered captures. */
import { verifyTrace } from './verify-trace.mjs';

const NAME = /^[a-z][a-z0-9_-]{0,47}$/;

function action(before, endpoint) {
  if (endpoint.status === null) return 'request';
  if (endpoint.status === 'supported') {
    return before.receipt === endpoint.receipt ? 'keep' : 'refresh';
  }
  return endpoint.status === 'refuted' ? 'withdraw' : 'pause';
}

function issue(trace, node, request) {
  if (typeof request !== 'string' || !NAME.test(request)) {
    throw new TypeError('Expected a request identifier');
  }
  if (typeof node !== 'string' || !Object.hasOwn(trace.nodes, node)) {
    throw new TypeError('Expected a declared target node');
  }
  const before = trace.before.nodes[node], reviewed = trace.after.nodes[node];
  if (before.status !== 'supported') {
    throw new Error('A reply requires a previously supported recommendation');
  }
  if (reviewed.receipt === null) throw new Error('Cannot issue a reply with missing inputs');

  // Flat ASCII fields in canonical order, ready for JSON.stringify.
  return {
    action: action(before, reviewed),
    before_receipt: before.receipt,
    before_snapshot: trace.before.fingerprint,
    format: 'premisewire/reply/1',
    node,
    request,
    reviewed_receipt: reviewed.receipt,
    reviewed_snapshot: trace.after.fingerprint,
    status: reviewed.status,
  };
}

export function issueReply(reviewTraceWire, beforePin, reviewedPin, node, request) {
  return issue(verifyTrace(reviewTraceWire, beforePin, reviewedPin), node, request);
}

function checkWire(wire, reply) {
  const expected = JSON.stringify(reply);
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) || wire.length > expected.length + 1) {
    throw new TypeError('Expected canonical UTF-8 reply');
  }
  const raw = typeof wire === 'string' ? wire :
    new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(wire);
  // Reissue from trusted inputs, so no field of the received reply controls verification.
  if (raw !== expected && raw !== expected + '\n') {
    throw new Error('Reply differs from the expected review');
  }
}

function changedOrigins(reviewed, latest, node) {
  // The two traces share a baseline. Only changes since the review belong here.
  const scope = new Set([node]), origins = [];
  for (const id of scope) {
    const now = latest.nodes[id];
    if (now.local === null || now.local !== reviewed.nodes[id].local) origins.push(id);
    for (const parent of Object.values(now.uses)) scope.add(parent);
  }
  return origins.sort();
}

/** The host must check writer prefixes from baseline to review and from review to latest. */
export function verifyReply(
  replyWire, reviewTraceWire, latestTraceWire, beforePin, reviewedPin, latestPin, node, request
) {
  const review = verifyTrace(reviewTraceWire, beforePin, reviewedPin);
  const reply = issue(review, node, request);
  checkWire(replyWire, reply);
  const latest = verifyTrace(latestTraceWire, beforePin, latestPin);
  const now = latest.after.nodes[node];
  const required = action(latest.before.nodes[node], now);
  const current = reply.reviewed_receipt === now.receipt;
  return {
    before_snapshot: beforePin,
    current,
    format: 'premisewire/delivery/1',
    issued_action: reply.action,
    latest_receipt: now.receipt,
    latest_snapshot: latestPin,
    latest_status: now.status,
    missing: latest.nodes[node].missing,
    node,
    origins: changedOrigins(review.after, latest.after, node),
    request,
    required_action: required,
    reviewed_receipt: reply.reviewed_receipt,
    reviewed_snapshot: reviewedPin,
    reviewed_status: reply.status,
    same_action: reply.action === required,
    same_snapshot: reviewedPin === latestPin,
    state: now.receipt === null ? 'blocked' : current ? 'current' : 'stale',
  };
}
