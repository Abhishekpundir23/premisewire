/** Check a proposed review step against a trace from a trusted pair of snapshots. */
import { verifyTrace } from './verify-trace.mjs';

const PROPOSALS = new Set(['keep', 'refresh', 'withdraw', 'pause', 'request', 'abstain']);

export function checkFollowup(wire, expectedBefore, expectedAfter, node, proposed = null) {
  const trace = verifyTrace(wire, expectedBefore, expectedAfter);
  if (typeof node !== 'string' || !Object.hasOwn(trace.nodes, node)) {
    throw new TypeError('Expected a declared target node');
  }
  if (proposed !== null && !PROPOSALS.has(proposed)) {
    throw new TypeError('Invalid follow-up proposal');
  }

  const earlier = trace.before.nodes[node], later = trace.after.nodes[node];
  if (earlier.status !== 'supported') {
    throw new Error('Follow-up requires a previously supported recommendation');
  }
  const { origins, missing } = trace.nodes[node];
  const current = earlier.receipt === later.receipt;
  let action;
  if (missing.length) action = 'request';
  else if (later.status === 'supported') action = current ? 'keep' : 'refresh';
  else if (later.status === 'refuted') action = 'withdraw';
  else if (later.status === 'unknown' || later.status === 'conflict') action = 'pause';
  else throw new Error('Unexpected decision status');

  return {
    node,
    before_snapshot: trace.before.fingerprint,
    after_snapshot: trace.after.fingerprint,
    before: earlier.status,
    after: later.status,
    receipt_current: current,
    origins,
    missing,
    action,
    proposed,
    matches: proposed === null ? null : proposed === action,
  };
}
