/** Check a proposed correction against an immutable journal. Never apply it. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';

const FORMAT = 'premisewire/correction-target/1';
const FORBIDDEN = /[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/u;

function check(ok, message) {
  if (!ok) throw new Error(message);
}

export function _localAssertionId(id, writer) {
  return typeof id === 'string' && id.startsWith(writer + ':') &&
    /^[a-z][a-z0-9_-]{0,47}:[1-9][0-9]{0,3}$/.test(id) &&
    Number(id.slice(writer.length + 1)) <= 2048;
}

function inputs(journal, request, proposal, writer, latest) {
  check(!isProxy(journal) && Journal.isJournal(journal), 'Expected a local journal');
  check(typeof writer === 'string' && /^[a-z][a-z0-9_-]{0,47}$/.test(writer) &&
    Object.hasOwn(journal.policy.sources, writer), 'Expected a declared writer');
  check(typeof request === 'string' && request.length <= 1024 && request.isWellFormed() &&
    /\P{White_Space}/u.test(request) && !FORBIDDEN.test(request) && [...request].length <= 512,
    'Expected 1–512 nonblank Unicode characters without control codes');
  check(proposal === null || _localAssertionId(proposal, writer), 'Expected a local assertion ID or null');
  check(typeof latest === 'function' && !isProxy(latest) && !isAsyncFunction(latest) &&
    !isGeneratorFunction(latest), 'Expected a synchronous permission reader');
}

export { inputs as _correctionInputs };

// Retain only the checked generation, even when the reader reuses a mutable object.
function sample(latest, pin, writer) {
  let state;
  try {
    state = _buildSnapshot(latest(), 256);
  } catch {
    throw new Error('Correction permission unavailable');
  }
  check(state && typeof state === 'object' && !Array.isArray(state) && Object.keys(state).length === 3 &&
    state.pin === pin && state.writer === writer && Number.isInteger(state.generation) &&
    state.generation >= 1 && state.generation <= 2147483647, 'Expected current correction permission');
  return state.generation;
}

function evaluate(journal, request, target, writer, latest, stable) {
  const pin = journal.pin;
  const generation = sample(latest, pin, writer);
  stable?.();
  let active = target === null;
  if (target !== null) {
    for (const row of journal.events) {
      if (row.agent !== writer) continue;
      if (row.kind === 'assert' && writer + ':' + row.seq === target) active = true;
      if (row.kind === 'retract' && row.value === target) active = false;
    }
  }
  check(sample(latest, pin, writer) === generation && journal.pin === pin,
    'Correction context changed during check');
  stable?.();
  check(active, 'Expected an active local assertion');
  const context = createHash('sha256').update(encode([pin, writer, generation, request])).digest('hex');
  return { format: FORMAT, context, target };
}

/** A null proposal means ask for clarification. The host retains the original inputs. */
export function checkCorrectionTarget(journal, request, proposal, writer, latest) {
  check(arguments.length === 5, 'Expected journal, request, proposal, writer and permission reader');
  inputs(journal, request, proposal, writer, latest);
  return evaluate(journal, request, proposal, writer, latest);
}

/** Verify the original bytes with independent host inputs and fresh permission samples. */
export function verifyCorrectionTarget(data, journal, request, proposal, writer, latest) {
  check(arguments.length === 6, 'Expected packet and correction inputs');
  inputs(journal, request, proposal, writer, latest);
  const raw = _buildBytes(data, 'correction target');
  check(raw.length <= 512, 'Expected at most 512 correction target bytes');
  let context;
  try {
    context = JSON.parse(raw.toString('utf8'))?.context;
  } catch {
    throw new Error('Invalid correction target packet');
  }
  // Rebuild only known fields. This rejects duplicate keys, malformed UTF-8,
  // alternate encodings and substituted proposals before consulting the host.
  check(typeof context === 'string' && /^[0-9a-f]{64}$/.test(context) &&
    raw.equals(Buffer.from(encode({ format: FORMAT, context, target: proposal }))),
    'Expected the canonical correction target packet');
  const result = evaluate(journal, request, proposal, writer, latest, () => {
    check(raw.equals(_buildBytes(data, 'correction target')), 'Packet changed during check');
  });
  check(result.context === context, 'Correction target differs from current context');
  return result;
}
