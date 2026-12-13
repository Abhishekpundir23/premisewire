/** Inspect an authority's historical acceptance and an archive's acknowledgement. */
import { createHash } from 'node:crypto';
import { issueReply, verifyReply } from './reply.mjs';

const FORMAT = 'premisewire/acceptance/1';
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;

function checkWire(wire, record) {
  // Rebuild every field from trusted inputs. Compare the original bytes so even
  // duplicate keys, different ordering and extra fields fail verification.
  const text = JSON.stringify(record);
  if (typeof wire === 'string' && (wire === text || wire === text + '\n')) return;
  if (wire instanceof Uint8Array &&
      (Buffer.from(text).equals(wire) || Buffer.from(text + '\n').equals(wire))) return;
  throw new Error('Expected canonical ' + record.format + ' for the trusted acceptance');
}

function binding(
  reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision
) {
  if (![authority, destination].every(name => typeof name === 'string' && NAME.test(name))) {
    throw new TypeError('Expected authority and destination identifiers');
  }
  if (!Number.isSafeInteger(revision) || revision < 1) {
    throw new TypeError('Expected a positive safe integer revision');
  }
  const reply = issueReply(reviewTraceWire, beforePin, reviewedPin, node, request);
  const delivery = verifyReply(
    JSON.stringify(reply), reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin,
    acceptedPin, node, request
  );
  if (!delivery.current) throw new Error('Reply was not current at the acceptance checkpoint');

  // All reply fields are ASCII and issueReply supplies them in canonical order.
  const basis = JSON.stringify([FORMAT, authority, destination, reply, revision, acceptedPin]);
  const id = createHash('sha256').update(basis).digest('hex');
  return { reply, delivery, id };
}

/** Check the record against the authority's pinned history at the time of acceptance. */
export function verifyAcceptance(
  wire, reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision
) {
  const { reply, delivery, id } = binding(
    reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
    node, request, authority, destination, revision
  );
  checkWire(wire, { authority, destination, format: FORMAT, id, reply, revision, snapshot: acceptedPin });
  return delivery;
}

/** Check the original acceptance binding. The host authenticates the archive. */
export function verifyAcceptanceAck(
  ackWire, reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision
) {
  const { id } = binding(
    reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
    node, request, authority, destination, revision
  );
  checkWire(ackWire, { authority, destination, format: 'premisewire/acceptance-ack/1', id, request });
  return true;
}
