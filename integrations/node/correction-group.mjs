/** Check one ordered display against a common publication and two full host snapshots. */
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionAnswer } from './correction-answer.mjs';
import { Journal } from './journal.mjs';

const LIMIT = 32768;
const ERROR = 'Current correction group unavailable.';
const wire = value => Buffer.from(encode(value));

function check(ok) {
  if (!ok) throw new Error(ERROR);
}

// Approval records include local Journals and binary packets, unlike a plain JSON grant.
// Read only own data properties, so inspecting a record cannot run a host accessor.
function field(object, key) {
  const entry = Object.getOwnPropertyDescriptor(object, key);
  check(entry?.enumerable && Object.hasOwn(entry, 'value'));
  return entry.value;
}

function approvalsSnapshot(approvals) {
  check(!isProxy(approvals) && Array.isArray(approvals) &&
    Object.getPrototypeOf(approvals) === Array.prototype &&
    approvals.length >= 1 && approvals.length <= 32 &&
    Reflect.ownKeys(approvals).length === approvals.length + 1);
  const rows = [];
  for (let i = 0; i < approvals.length; i++) {
    const row = field(approvals, i);
    check(row && typeof row === 'object' && !isProxy(row) &&
      [null, Object.prototype].includes(Object.getPrototypeOf(row)) &&
      Reflect.ownKeys(row).length === 6);
    const before = field(row, 'before'), after = field(row, 'after');
    check(!isProxy(before) && !isProxy(after) && Journal.isJournal(before) && Journal.isJournal(after));
    const data = _buildBytes(field(row, 'data'), 'correction edit');
    check(data.length <= 1024);
    rows.push({
      row, data, before, after, edit: _buildSnapshot(field(row, 'edit'), 8192),
      reviewId: field(row, 'reviewId'), generation: field(row, 'generation'),
    });
  }
  return rows;
}

/** The host reads one coherent grant for all selected corrections on every sample. */
export function verifyCorrectionGroup(bytes, approvals, current, latest) {
  try {
    check(arguments.length === 4 && !isProxy(current) && Journal.isJournal(current));
    check(typeof latest === 'function' && !isProxy(latest) && !isAsyncFunction(latest) &&
      !isGeneratorFunction(latest));
    const packet = _buildBytes(bytes, 'correction group');
    check(packet.length <= LIMIT);
    const candidate = _buildSnapshot(JSON.parse(packet.toString('utf8')), LIMIT);
    const { receiver, pin } = current;
    const saved = approvalsSnapshot(approvals);
    check(candidate.format === 'premisewire/correction-group/1' &&
      candidate.receiver === receiver && candidate.pin === pin &&
      Array.isArray(candidate.answers) && candidate.answers.length === saved.length &&
      Object.keys(candidate).length === 4 && wire(candidate).equals(packet));

    function sample() {
      const state = _buildSnapshot(latest(), LIMIT);
      check(state?.scope === 'correction-group' && state.receiver === receiver && state.pin === pin &&
        Object.keys(state).length === 4 && Array.isArray(state.grants) &&
        state.grants.length === saved.length);
      const now = approvalsSnapshot(approvals);
      check(packet.equals(_buildBytes(bytes, 'correction group')) && saved.length === now.length &&
        saved.every((a, i) => a.row === now[i].row && a.before === now[i].before &&
          a.after === now[i].after && a.reviewId === now[i].reviewId &&
          a.generation === now[i].generation && a.data.equals(now[i].data) &&
          encode(a.edit) === encode(now[i].edit)));
      return state;
    }

    const opening = sample();
    const seen = new Set();
    const answers = saved.map(({ data, before, after, edit, reviewId, generation }, i) => {
      const grant = opening.grants[i];
      check(grant && Object.keys(grant).length === 4 && !seen.has(grant.correction));
      seen.add(grant.correction);
      const single = {
        scope: 'correction-answer', receiver, pin,
        goal: grant.goal, after: grant.after, generation: grant.generation,
      };
      const answer = verifyCorrectionAnswer(wire(candidate.answers[i]), data, before, after,
        current, edit, reviewId, generation, () => single);
      check(answer.correction === grant.correction);
      return answer;
    });
    const result = { format: 'premisewire/correction-group/1', receiver, pin, answers };
    check(wire(result).equals(packet) && encode(opening) === encode(sample()));
    return result;
  } catch {
    // Disclose neither the failing row nor details of the host's access decision.
    throw new Error(ERROR);
  }
}
