/** Offer a review to a separate desk and answer its live confirmation probe. */
import {
  agreement, decode, exact, hash, identifier, identity, offerFormat, pin, route, routeScope,
  unavailable, withdrawalAck,
} from './review-wire.mjs';

function source(request, slots, host) {
  const { review, pending } = agreement(request, slots, host);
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
    const { format, id } = withdrawalAck(request, routeScope(request, host), identifier(offer, encoding));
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
