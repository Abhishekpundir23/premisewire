/** Read-only notice and acknowledgement checks against host-selected records. */
import { createHash } from 'node:crypto';
import { issueReply, verifyReply } from './reply.mjs';

const NOTICE = 'premisewire/notice/1';
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;

function binding(reviewTraceWire, beforePin, reviewedPin, node, request, destination) {
  if (typeof destination !== 'string' || !NAME.test(destination)) {
    throw new TypeError('Expected a destination identifier');
  }
  const reply = issueReply(reviewTraceWire, beforePin, reviewedPin, node, request);
  // issueReply returns canonical ASCII fields, including both snapshot pins.
  const id = createHash('sha256').update(JSON.stringify([NOTICE, destination, reply])).digest('hex');
  return { reply, id };
}

function checkWire(wire, record) {
  // Compare the complete canonical representation, never fields chosen by the peer.
  const text = JSON.stringify(record);
  if (typeof wire === 'string' && (wire === text || wire === text + '\n')) return;
  if (wire instanceof Uint8Array &&
      (Buffer.from(text).equals(wire) || Buffer.from(text + '\n').equals(wire))) return;
  throw new Error('Expected canonical ' + record.format + ' for the registered review');
}

/** The host supplies ordered histories and a fresh recipient checkpoint. */
export function verifyNotice(
  noticeWire, reviewTraceWire, latestTraceWire, beforePin, reviewedPin, latestPin,
  node, request, destination
) {
  const { reply, id } = binding(reviewTraceWire, beforePin, reviewedPin, node, request, destination);
  checkWire(noticeWire, {
    action: reply.action,
    destination,
    format: NOTICE,
    id,
    node,
    receipt: reply.reviewed_receipt,
    request,
  });
  return verifyReply(
    JSON.stringify(reply), reviewTraceWire, latestTraceWire, beforePin, reviewedPin, latestPin,
    node, request
  );
}

/** Check only the original binding. The host must authenticate the recipient. */
export function verifyAcknowledgement(
  ackWire, reviewTraceWire, beforePin, reviewedPin, node, request, destination
) {
  const { id } = binding(reviewTraceWire, beforePin, reviewedPin, node, request, destination);
  checkWire(ackWire, { destination, format: 'premisewire/notice-ack/1', id, request });
  return true;
}

/** A retired request closed without an effect. Its response cannot acknowledge a commit. */
export function verifyRetirement(
  retirementWire, reviewTraceWire, beforePin, reviewedPin, node, request, destination
) {
  const { id } = binding(reviewTraceWire, beforePin, reviewedPin, node, request, destination);
  checkWire(retirementWire, { destination, format: 'premisewire/notice-retired/1', id, request });
  return true;
}
