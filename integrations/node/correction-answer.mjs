/** Recompute a current answer without copying evidence or accepting a cached verdict. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionChange } from './correction-edit.mjs';
import { Journal } from './journal.mjs';

function check(ok) {
  if (!ok) throw new Error('Current correction answer unavailable.');
}

function reports(current, goal) {
  // Each withdrawal names one assertion, even if the writer repeated it.
  const active = new Map();
  for (const row of current.events) {
    if (row.kind === 'retract') active.delete(row.value);
    else if (row.value === goal || row.value === '!' + goal) {
      active.set(row.agent + ':' + row.seq, row.value);
    }
  }
  let support = 0;
  for (const value of active.values()) if (value === goal) support++;
  const opposition = active.size - support;
  const status = support ? (opposition ? 'conflict' : 'supported') :
    (opposition ? 'refuted' : 'unknown');
  return { status, support, opposition };
}

function evaluate(args, saved) {
  check(args.length === 8);
  const [data, before, after, current, edit, reviewId, generation, latest] = args;
  check(!isProxy(current) && Journal.isJournal(current));
  check(typeof latest === 'function' && !isProxy(latest) && !isAsyncFunction(latest) &&
    !isGeneratorFunction(latest));
  const answer = saved && _buildBytes(saved.bytes, 'correction answer');
  check(!saved || answer.length <= 1024);
  const packet = _buildBytes(data, 'correction edit');
  const intent = _buildSnapshot(edit, 8192);
  const change = verifyCorrectionChange(packet, before, after, intent, reviewId, generation);
  check(current.pins.includes(change.after));

  const { receiver, pin } = current;
  const { goal } = change;
  function sample() {
    const grant = _buildSnapshot(latest(), 1024);
    check(grant && typeof grant === 'object' && !Array.isArray(grant) &&
      Object.keys(grant).length === 6 && grant.scope === 'correction-answer' &&
      grant.receiver === receiver && grant.goal === goal && grant.after === change.after &&
      grant.pin === pin && Number.isInteger(grant.generation) &&
      grant.generation >= 1 && grant.generation <= 2147483647);
    check(packet.equals(_buildBytes(data, 'correction edit')) &&
      encode(intent) === encode(_buildSnapshot(edit, 8192)));
    check(!saved || answer.equals(_buildBytes(saved.bytes, 'correction answer')));
    return grant.generation;
  }
  const display = sample();
  const result = {
    format: 'premisewire/correction-answer/1',
    correction: createHash('sha256').update(encode(change)).digest('hex'),
    receiver, goal, after: change.after, pin, generation: display, at_edit: change.status,
    ...reports(current, goal),
  };
  check(sample() === display);
  check(!saved || answer.equals(Buffer.from(encode(result))));
  return result;
}

function read(args, saved) {
  try {
    return evaluate(args, saved);
  } catch {
    // The host may have revoked access. Never expose private inputs or callback errors.
    throw new Error('Current correction answer unavailable.');
  }
}

export function correctionAnswer(...args) {
  return read(args);
}

export function verifyCorrectionAnswer(bytes, ...args) {
  return read(args, { bytes });
}

export function renderCorrectionAnswer(...args) {
  const row = read(args);
  const lines = [
    'Current ' + row.goal + '    ' + row.status,
    'Active reports    ' + row.support + ' for, ' + row.opposition + ' against',
  ];
  if (row.after !== row.pin) lines.push('At correction    ' + row.at_edit);
  return lines.join('\n');
}
