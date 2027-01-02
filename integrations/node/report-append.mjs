/** Keep the short view's slots stable when the desk reveals the remaining names. */
import { createHash } from 'node:crypto';
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { expandReport } from './report-focus.mjs';
import { answerReport } from './report-menu.mjs';

const ERROR = 'Current report unavailable.';
const wire = value => Buffer.from(encode(value));

function check(ok) {
  if (!ok) throw new Error(ERROR);
}

function packet(bytes) {
  const saved = _buildBytes(bytes, 'report');
  check(saved.length <= 4096);
  return saved;
}

function choice(value) {
  if (value === null) return null;
  const pair = _buildSnapshot(value, 128);
  check(Array.isArray(pair) && pair.length === 2);
  const [slot, name] = pair;
  check(Number.isInteger(slot) && slot >= 1 && slot <= 32);
  check(typeof name === 'string' && name.length <= 64 && /^[A-Za-z0-9]+(?: [A-Za-z0-9]+)*$/.test(name));
  return pair;
}

function checked(bytes, question, requestId, panelBytes, current, catalog, latest, resolve, reply) {
  try {
    const original = packet(bytes);
    const supplied = reply && packet(reply.bytes);
    const selected = reply && choice(reply.selection);

    // The full-menu verifier guards the panel and catalog. Hold the displayed
    // bytes and the confirmed pair stable across both sets of live checks.
    function guard(fn) {
      check(typeof fn === 'function' && !isProxy(fn) && !isAsyncFunction(fn) && !isGeneratorFunction(fn));
      return (...args) => {
        const result = fn(...args);
        check(original.equals(packet(bytes)));
        if (reply) check(supplied.equals(packet(reply.bytes)) &&
          encode(selected) === encode(choice(reply.selection)));
        return result;
      };
    }
    const args = [question, requestId, panelBytes, current, catalog, guard(latest), guard(resolve)];
    const menu = expandReport(original, ...args);
    // expandReport has matched the entire original packet to the freshly
    // derived short view. Only now use its rows to build the display order.
    const { prefix, rows, suffix, more } = JSON.parse(original.toString('utf8'));
    check(more === true);
    const first = rows.map(row => [prefix, row, suffix].filter(Boolean).join(' '));
    const labels = menu.labels.filter(name => !first.includes(name));
    check(labels.length > 0 && labels.length + first.length === menu.labels.length);
    const append = {
      format: 'premisewire/report-append/1',
      focus: createHash('sha256').update(original).digest('hex'),
      labels,
    };
    if (!reply) return append;
    check(supplied.equals(wire(append)));
    if (selected !== null) check(first.concat(labels)[selected[0] - 1] === selected[1]);
    return answerReport(wire(menu), selected === null ? null : selected[1], ...args);
  } catch {
    throw new Error(ERROR);
  }
}

/** Recheck a partial view and return only names missing from the original display. */
export function appendReports(focusBytes, question, requestId, panelBytes, current, catalog, latest, resolve) {
  check(arguments.length === 8);
  return checked(focusBytes, question, requestId, panelBytes, current, catalog, latest, resolve);
}

/** Confirm [one-based display slot, exact full name] or null for a decline. */
export function answerAppend(focusBytes, appendBytes, selection, question, requestId, panelBytes,
  current, catalog, latest, resolve) {
  check(arguments.length === 10);
  return checked(focusBytes, question, requestId, panelBytes, current, catalog, latest, resolve,
    { bytes: appendBytes, selection });
}
