/** Assess a verified historical decision against a separately trusted latest capture. */
import { verifyAcceptance } from './acceptance.mjs';
import { verifyReply } from './reply.mjs';

function decision(status, same) {
  if (status === null) return 'wait';
  if (status !== 'supported') return 'reject';
  return same ? 'rely' : 'refresh';
}

/** All traces start at the same baseline. The host checks continuity between endpoints. */
export function assessAcceptance(
  wire, reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision, latestTraceWire, latestPin, latestRevision
) {
  // Verify the exact bytes that will supply the nested reply, even for a shared byte view.
  if (wire instanceof Uint8Array) {
    if (wire.length > 2048) throw new TypeError('Oversize acceptance');
    wire = Buffer.from(wire);
  }
  const accepted = verifyAcceptance(
    wire, reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
    node, request, authority, destination, revision
  );
  const unreachable = latestTraceWire === null && latestPin === null && latestRevision === null;
  let latest = null;
  if (!unreachable) {
    if (!Number.isSafeInteger(latestRevision) || latestRevision < revision ||
        (latestRevision === revision && latestPin !== acceptedPin)) {
      throw new Error('Latest checkpoint precedes or conflicts with acceptance');
    }
    const record = JSON.parse(typeof wire === 'string' ? wire : wire.toString('utf8'));
    latest = verifyReply(
      JSON.stringify(record.reply), reviewTraceWire, latestTraceWire, beforePin, reviewedPin,
      latestPin, node, request
    );
  }
  const status = latest?.latest_status ?? null;
  const same = status === null ? null : latest.current;
  return {
    at_acceptance: {
      decision: decision(accepted.reviewed_status, true),
      revision,
      snapshot: acceptedPin,
      status: accepted.reviewed_status,
    },
    authority,
    destination,
    format: 'premisewire/assessment/1',
    node,
    now: {
      availability: unreachable ? 'authority_unreachable' :
        status === null ? 'missing_inputs' : 'available',
      decision: decision(status, same),
      missing: latest?.missing ?? [],
      revision: latestRevision,
      same_evidence: same,
      snapshot: latestPin,
      status,
    },
    request,
  };
}
