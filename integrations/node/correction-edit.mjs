/** Check one reviewed correction against two independently trusted journal boundaries. */
import { createHash } from 'node:crypto';
import { isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { _localAssertionId } from './correction-target.mjs';
import { Journal } from './journal.mjs';

const FORMAT = 'premisewire/correction-edit/1';
const NAME = /^[a-z][a-z0-9_-]{0,47}$/;
const FORBIDDEN = /[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/u;

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function text(value) {
  return typeof value === 'string' && value.length <= 1024 && value.isWellFormed() &&
    /\P{White_Space}/u.test(value) && !FORBIDDEN.test(value) && [...value].length <= 512;
}

function inputs(before, input) {
  const edit = _buildSnapshot(input, 8192);
  check(edit && typeof edit === 'object' && !Array.isArray(edit) && Object.keys(edit).length === 8 &&
    typeof edit.conversation === 'string' && NAME.test(edit.conversation) &&
    Number.isSafeInteger(edit.sequence) && edit.sequence > 0 &&
    ['short', 'all', 'expanded'].includes(edit.stage) &&
    typeof edit.writer === 'string' && NAME.test(edit.writer) &&
    _localAssertionId(edit.target, edit.writer) && text(edit.request) && text(edit.evidence),
    'Expected the original reviewed correction');

  const target = before.events.find(row => row.agent === edit.writer &&
    row.agent + ':' + row.seq === edit.target);
  check(target?.kind === 'assert', 'Expected an assertion from the original writer');
  const negative = target.value.startsWith('!');
  const goal = negative ? target.value.slice(1) : target.value;
  check(edit.replacement === null || edit.replacement === (negative ? goal : '!' + goal),
    'Expected a withdrawal or the opposite literal for the same claim');
  return { edit, goal };
}

/** The host supplies the intended edit, original review queue ID and write grant generation. */
export function verifyCorrectionChange(data, before, after, input, reviewId, generation) {
  check(arguments.length === 6, 'Expected packet, journals, intended edit and review context');
  const bytes = _buildBytes(data, 'correction edit');
  check(bytes.length <= 1024, 'Expected at most 1024 correction edit bytes');
  check(!isProxy(before) && !isProxy(after) && Journal.isJournal(before) && Journal.isJournal(after),
    'Expected two local journals');
  check(typeof reviewId === 'string' && /^[0-9a-f]{32}$/.test(reviewId) &&
    Number.isInteger(generation) && generation >= 1 && generation <= 2147483647,
    'Expected the original review queue and grant generation');

  // The previous pin binds the receiver and every earlier publication boundary.
  // Journal replay already requires the retracted assertion to be active.
  check(after.pins.at(-2) === before.pin && after.boundaries.at(-1).kind === 'commit',
    'Expected one complete commit after the reviewed history');
  const { edit, goal } = inputs(before, input);
  const rows = after.events.slice(before.events.length);
  check(rows.length === (edit.replacement === null ? 1 : 2) &&
    rows.every(row => row.agent === edit.writer && row.evidence === edit.evidence) &&
    rows[0].kind === 'retract' && rows[0].value === edit.target &&
    (rows.length === 1 || (rows[1].kind === 'assert' && rows[1].value === edit.replacement)),
    'Committed events differ from the intended correction');

  const visibility = after.visibility(goal, { since: before.pin });
  const context = createHash('sha256').update(encode([FORMAT, reviewId, generation, edit])).digest('hex');
  const result = {
    format: FORMAT, context, before: before.pin, after: after.pin, goal,
    prior: visibility.before, status: visibility.after, events: rows.map(row => row.agent + ':' + row.seq),
  };
  check(bytes.equals(Buffer.from(encode(result))), 'Correction change differs from the checked history');
  return result;
}
