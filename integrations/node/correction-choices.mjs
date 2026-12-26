/** Offer active assertions for review. Only the user selects a record. */
import { createHash } from 'node:crypto';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { _correctionInputs, _localAssertionId } from './correction-target.mjs';

const MENU = 'premisewire/correction-choices/1';
const REPLY = 'premisewire/correction-choice/1';
const OMIT = new Set(('a an the my our your is was to in of on for at it i me we please correct ' +
  'correction change fix update revise result report claim statement entry job').split(' '));
const hash = bytes => createHash('sha256').update(bytes).digest('hex');

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function terms(text) {
  // Extract ASCII runs first. Unicode case folding can introduce new ASCII letters.
  const words = text.match(/[A-Za-z0-9]+/g) ?? [];
  return new Set(words.map(word => word.toLowerCase()).filter(word => !OMIT.has(word)));
}

function choicesFor(journal, writer, request, view) {
  const active = new Map();
  for (const row of journal.events) {
    if (row.agent !== writer) continue;
    if (row.kind === 'assert') active.set(writer + ':' + row.seq, row);
    else active.delete(row.value);
  }
  if (view === 'all') return { choices: [...active.keys()], more: false };

  const wanted = terms(request), counts = new Map(), ranked = [];
  for (const [id, row] of active) {
    const shared = [...terms(row.value + ' ' + row.evidence)].filter(term => wanted.has(term));
    for (const term of shared) counts.set(term, (counts.get(term) ?? 0) + 1);
    ranked.push({ id, seq: row.seq, shared });
  }
  for (const row of ranked) {
    row.score = row.shared.reduce((sum, term) => sum + active.size + 1 - counts.get(term), 0);
  }
  ranked.sort((a, b) => b.score - a.score || b.seq - a.seq);
  return { choices: ranked.slice(0, 2).map(row => row.id), more: ranked.length > 2 };
}

// Authorizing a single proposed target does not grant display of the writer's history.
function sample(latest, pin, writer) {
  let state;
  try {
    state = _buildSnapshot(latest(), 256);
  } catch {
    throw new Error('Correction display permission unavailable');
  }
  check(state && typeof state === 'object' && !Array.isArray(state) && Object.keys(state).length === 4 &&
    state.scope === 'correction-choices' && state.pin === pin && state.writer === writer &&
    Number.isInteger(state.generation) && state.generation >= 1 && state.generation <= 2147483647,
    'Expected current correction display permission');
  return state.generation;
}

function readMenu(raw, writer, view) {
  check(raw.length <= 131072, 'Expected at most 131072 menu bytes');
  let menu;
  try {
    menu = JSON.parse(raw.toString('utf8'));
  } catch {
    throw new Error('Invalid correction menu');
  }
  const { context, choices, more } = menu ?? {};
  check(typeof context === 'string' && /^[0-9a-f]{64}$/.test(context) && typeof more === 'boolean' &&
    Array.isArray(choices) && choices.length <= (view === 'short' ? 2 : 2048) &&
    (!more || (view === 'short' && choices.length === 2)) &&
    choices.every(id => _localAssertionId(id, writer)) && new Set(choices).size === choices.length,
    'Expected distinct local assertion IDs and menu fields');
  // Bind the host's view, rejecting any extra, duplicated or noncanonical fields.
  check(raw.equals(Buffer.from(encode({ format: MENU, context, view, choices, more }))),
    'Expected canonical correction menu');
  return { choices, more };
}

function evaluate(journal, request, writer, view, latest, saved) {
  _correctionInputs(journal, request, null, writer, latest);
  check(view === 'short' || view === 'all', 'Expected short or all view');
  const packets = [];
  let raw, reply;
  if (saved) {
    raw = _buildBytes(saved.menu, 'correction menu');
    const { choices, more } = readMenu(raw, writer, view);
    packets.push([saved.menu, raw]);
    if (Object.hasOwn(saved, 'selection')) {
      const { selection } = saved;
      check(selection === null || (selection === 'all' ? more : choices.includes(selection)),
        'Expected a displayed correction choice');
      reply = { format: REPLY, menu: hash(raw), selection };
      if (Object.hasOwn(saved, 'reply')) {
        const received = _buildBytes(saved.reply, 'correction reply');
        check(received.length <= 512 && received.equals(Buffer.from(encode(reply))),
          'Expected canonical reply for this menu and selection');
        packets.push([saved.reply, received]);
      }
    }
  }

  const pin = journal.pin;
  function read() {
    const generation = sample(latest, pin, writer);
    for (const [data, bytes] of packets) {
      check(bytes.equals(_buildBytes(data, 'correction packet')), 'Packet changed during check');
    }
    return generation;
  }
  const generation = read();
  const context = hash(encode([pin, writer, generation, request]));
  const menu = { format: MENU, context, view, ...choicesFor(journal, writer, request, view) };
  check(read() === generation && journal.pin === pin, 'Correction context changed during check');
  check(!raw || raw.equals(Buffer.from(encode(menu))), 'Menu differs from current correction context');
  return reply ?? menu;
}

export function correctionChoices(journal, request, writer, view, latest) {
  check(arguments.length === 5, 'Expected journal, request, writer, view and permission reader');
  return evaluate(journal, request, writer, view, latest);
}

export function verifyCorrectionChoices(menu, journal, request, writer, view, latest) {
  check(arguments.length === 6, 'Expected menu and correction inputs');
  return evaluate(journal, request, writer, view, latest, { menu });
}

export function answerCorrectionChoices(menu, journal, request, selection, writer, view, latest) {
  check(arguments.length === 7, 'Expected menu, selection and correction inputs');
  return evaluate(journal, request, writer, view, latest, { menu, selection });
}

export function verifyCorrectionChoice(reply, menu, journal, request, selection, writer, view, latest) {
  check(arguments.length === 8, 'Expected reply, menu, selection and correction inputs');
  return evaluate(journal, request, writer, view, latest, { reply, menu, selection });
}
