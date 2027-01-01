/** Check a question and one explicit label against independently displayable reports. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionPanel } from './correction-panel.mjs';

const ERROR = 'Current report unavailable.';
const hash = data => createHash('sha256').update(data).digest('hex');
const validLabel = name => typeof name === 'string' && name.length <= 64 &&
  /^[A-Za-z0-9]+(?: [A-Za-z0-9]+)*$/.test(name);

function check(ok) {
  if (!ok) throw new Error(ERROR);
}

function names(rows) {
  check(Array.isArray(rows) && rows.length >= 1 && rows.length <= 32);
  const labels = new Map(), seen = new Set();
  for (const row of rows) {
    check(Array.isArray(row) && row.length === 2);
    const [id, label] = row;
    check(typeof id === 'string' && /^[a-f0-9]{64}$/.test(id) && !labels.has(id));
    check(validLabel(label) && !seen.has(label.toLowerCase()));
    labels.set(id, label);
    seen.add(label.toLowerCase());
  }
  return labels;
}

function checked(question, requestId, panelBytes, current, catalog, latest, resolve, reply) {
  try {
    check(typeof question === 'string' && question.length <= 512 && question.isWellFormed() &&
      Buffer.byteLength(question) <= 512 && /[^ ]/.test(question) && !/[\x00-\x1f\x7f-\x9f]/.test(question));
    check(typeof requestId === 'string' && /^[a-f0-9]{32}$/.test(requestId));
    const packet = _buildBytes(panelBytes, 'report panel');
    check(packet.length <= 32768);
    const supplied = reply && _buildBytes(reply.bytes, 'report menu');
    if (reply) check(supplied.length <= 4096 && (reply.selection === null || validLabel(reply.selection)));
    const rows = _buildSnapshot(catalog, 8192), original = encode(rows);
    const byId = names(rows);

    // A lookup can revise the host's inputs. Bind even the labels and the
    // supplied menu through the last grant check, including on a decline.
    function guard(fn) {
      check(typeof fn === 'function' && !isProxy(fn) && !isAsyncFunction(fn) && !isGeneratorFunction(fn));
      return (...args) => {
        const result = fn(...args);
        check(original === encode(_buildSnapshot(catalog, 8192)) &&
          packet.equals(_buildBytes(panelBytes, 'report panel')) &&
          (!reply || supplied.equals(_buildBytes(reply.bytes, 'report menu'))));
        return result;
      };
    }

    const sections = rows.map(([id]) => [id]);
    const { answers } = verifyCorrectionPanel(packet, sections, current, guard(latest), guard(resolve));
    const labels = answers.map(row => byId.get(row.correction));
    const ticket = hash(encode({
      format: 'premisewire/report-context/1', question, request: requestId, panel: hash(packet), labels,
    }));
    const menu = { format: 'premisewire/report-menu/1', labels, ticket };
    if (!reply) return menu;

    check(supplied.equals(Buffer.from(encode(menu))));
    if (reply.selection === null) return null;
    const index = labels.indexOf(reply.selection);
    check(index >= 0);
    const { status, support, opposition } = answers[index];
    return { label: reply.selection, status, support, opposition };
  } catch {
    throw new Error(ERROR);
  }
}

/** Offer only labels from the host's verified current selection. */
export function reportMenu(question, requestId, panelBytes, current, catalog, latest, resolve) {
  check(arguments.length === 7);
  return checked(question, requestId, panelBytes, current, catalog, latest, resolve);
}

/** The host supplies its own confirmed label, or null to decline the entire menu. */
export function answerReport(menuBytes, selection, question, requestId, panelBytes, current,
  catalog, latest, resolve) {
  check(arguments.length === 9);
  return checked(question, requestId, panelBytes, current, catalog, latest, resolve,
    { bytes: menuBytes, selection });
}
