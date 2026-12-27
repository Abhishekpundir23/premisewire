/** Rebuild Show all locally and check a separate, explicit user selection. */
import { createHash } from 'node:crypto';
import { _buildBytes } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { correctionChoices, verifyCorrectionChoice } from './correction-choices.mjs';
import { _correctionInputs, _localAssertionId } from './correction-target.mjs';

const DISPLAY = 'premisewire/correction-expansion/1';
const REPLY = 'premisewire/expanded-choice/1';
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const packet = value => Buffer.from(encode(value));

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function parse(bytes) {
  try {
    return JSON.parse(bytes.toString('utf8'));
  } catch {
    throw new Error('Invalid correction data');
  }
}

function checkDisplay(raw, parent, head, writer, selection) {
  const choices = parse(raw)?.choices;
  const seq = id => Number(id.slice(writer.length + 1));
  check(Array.isArray(choices) && choices.length >= 3 && choices.length <= 2048 &&
    choices.every(id => _localAssertionId(id, writer)) && new Set(choices).size === choices.length &&
    choices[0] === head[0] && choices[1] === head[1] &&
    choices.every((id, i) => i < 3 || seq(choices[i - 1]) < seq(id)) &&
    raw.equals(packet({ format: DISPLAY, parent, choices })), 'Expected canonical expanded display');
  check(selection === null || choices.includes(selection), 'Expected a displayed correction choice');
}

function evaluate(menu, more, journal, request, writer, latest, saved) {
  // Validate the original reader before wrapping it for the two live checks.
  _correctionInputs(journal, request, saved ? saved.selection : null, writer, latest);
  const packets = [];
  function keep(data, limit = 512) {
    const bytes = _buildBytes(data, 'correction packet');
    check(bytes.length <= limit, 'Correction data too large');
    packets.push([data, bytes]);
    return bytes;
  }
  function read() {
    const grant = latest();
    for (const [data, bytes] of packets) {
      check(bytes.equals(_buildBytes(data, 'correction packet')), 'Packet changed during check');
    }
    return grant;
  }

  const short = keep(menu), allReply = keep(more);
  const { context, choices: head } = parse(short) ?? {};
  check(Array.isArray(head) && head.length === 2, 'Expected two short choices');
  const parent = hash(allReply);
  let display, reply;
  if (saved) {
    display = keep(saved.display, 131072);
    checkDisplay(display, parent, head, writer, saved.selection);
    reply = { format: REPLY, display: hash(display), selection: saved.selection };
    if (Object.hasOwn(saved, 'reply')) {
      check(keep(saved.reply).equals(packet(reply)), 'Expected canonical expanded choice');
    }
  }

  // The original verifier checks both packet shapes and their binding before reading permission.
  verifyCorrectionChoice(allReply, short, journal, request, 'all', writer, 'short', read);
  const all = correctionChoices(journal, request, writer, 'all', read);
  check(all.context === context, 'Correction context changed between views');
  const choices = [...head, ...all.choices.filter(id => !head.includes(id))];
  const expanded = { format: DISPLAY, parent, choices };
  check(!display || display.equals(packet(expanded)), 'Display differs from current choices');
  return reply ?? expanded;
}

export function expandCorrectionChoices(menu, more, journal, request, writer, latest) {
  check(arguments.length === 6, 'Expected short menu, Show all reply and correction inputs');
  return evaluate(menu, more, journal, request, writer, latest);
}

export function answerExpandedChoices(display, menu, more, journal, request, selection, writer, latest) {
  check(arguments.length === 8, 'Expected display, short menu, Show all reply, selection and correction inputs');
  return evaluate(menu, more, journal, request, writer, latest, { display, selection });
}

export function verifyExpandedChoice(reply, display, menu, more, journal, request, selection, writer, latest) {
  check(arguments.length === 9, 'Expected expanded reply, display and original correction inputs');
  return evaluate(menu, more, journal, request, writer, latest, { display, selection, reply });
}
