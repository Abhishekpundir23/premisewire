/** Resolve only an operation selected independently by the caller. */
import { encodeChallenge } from './challenge.mjs';
import { resolveScope, scopeRequest } from './scope.mjs';

export function resolveConfirmedScope(wire, { confirmed, caseId, baseline, grant, load, latest }) {
  const expected = encodeChallenge(scopeRequest(caseId, baseline, confirmed));
  if (!(typeof wire === 'string' || wire instanceof Uint8Array) || Buffer.byteLength(wire) > 1024) {
    throw new Error('Expected up to 1024 bytes of UTF-8 JSON');
  }
  const data = Buffer.from(wire);
  if (!data.equals(Buffer.from(expected)) && !data.equals(Buffer.from(expected + '\n'))) {
    throw new Error('Message differs from the independently confirmed operation');
  }
  return resolveScope(expected, { caseId, baseline, grant, load, latest });
}
