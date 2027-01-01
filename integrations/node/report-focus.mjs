/** Ask about similar reports without changing the full menu or the host's order. */
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { answerReport, reportMenu } from './report-menu.mjs';

const ERROR = 'Current report unavailable.';
const EXPAND = Symbol('expand');
const wire = value => Buffer.from(encode(value));

function check(ok) {
  if (!ok) throw new Error(ERROR);
}

// Keep every best match. Among the smallest groups containing them all,
// prefer the first distinguishing word in the question.
function group(question, words) {
  const all = words.map((_, i) => i);
  const tokens = new Set((question.match(/[A-Za-z0-9]+/g) ?? []).map(s => s.toLowerCase()));
  const names = words.map(row => new Set(row.map(s => s.toLowerCase())));
  const score = names.map(row => [...row].filter(s => tokens.has(s)).length);
  const best = Math.max(...score);
  if (!best) return all;

  const leaders = all.filter(i => score[i] === best);
  let selected = all;
  for (const token of tokens) {
    const matches = all.filter(i => names[i].has(token));
    if (matches.length >= 2 && matches.length <= 4 && matches.length < selected.length &&
        leaders.every(i => names[i].has(token))) selected = matches;
  }
  return selected;
}

// Try the greatest saving first, preferring longer prefixes at equal cost.
// Even a name behind Show all can make a shortened row ambiguous.
function shorten(labels, words, selected) {
  const names = selected.map(i => words[i]);
  const padded = labels.map(s => ' ' + s.toLowerCase() + ' ');
  const limit = names.length === 1 ? 0 : Math.min(...names.map(row => row.length)) - 1;
  for (let cut = limit; cut > 0; cut--) {
    for (let left = cut; left >= 0; left--) {
      const right = cut - left;
      const prefix = names[0].slice(0, left).join(' ');
      const suffix = names[0].slice(names[0].length - right).join(' ');
      if (!names.every(row => row.slice(0, left).join(' ') === prefix &&
          row.slice(row.length - right).join(' ') === suffix)) continue;
      const rows = names.map(row => row.slice(left, row.length - right).join(' '));
      if (rows.some((row, i) => padded.some((label, j) =>
        j !== selected[i] && label.includes(' ' + row.toLowerCase() + ' ')))) continue;
      return { prefix, suffix, rows };
    }
  }
  return { prefix: '', suffix: '', rows: selected.map(i => labels[i]) };
}

function focus(question, { ticket, labels }) {
  const words = labels.map(label => label.split(' '));
  const selected = group(question, words);
  const more = selected.length < labels.length;
  const offer = shorten(labels, words, selected);
  const { prefix, suffix, rows } = offer;
  const cost = strings => strings.reduce((n, s) => n + (s ? s.split(' ').length : 0), 0);
  const overhead = (prefix || suffix ? 1 : 0) + (more ? 3 : 0);
  const base = { format: 'premisewire/report-focus/1', ticket };
  return cost([prefix, suffix, ...rows]) + overhead < cost(labels)
    ? { ...base, ...offer, more }
    : { ...base, prefix: '', suffix: '', rows: labels, more: false };
}

function reply(bytes, selection, question, requestId, panelBytes, current, catalog, latest, resolve) {
  try {
    const saved = _buildBytes(bytes, 'report focus');
    check(saved.length <= 4096);
    if (selection !== EXPAND && selection !== null) {
      check(typeof selection === 'string' && selection.length <= 64 &&
        /^[A-Za-z0-9]+(?: [A-Za-z0-9]+)*$/.test(selection));
    }
    // reportMenu and answerReport bind the panel and catalog around each
    // callback. Keep the original focus stable through both checks as well.
    function guard(fn) {
      check(typeof fn === 'function' && !isProxy(fn) && !isAsyncFunction(fn) && !isGeneratorFunction(fn));
      return (...args) => {
        const result = fn(...args);
        check(saved.equals(_buildBytes(bytes, 'report focus')));
        return result;
      };
    }
    const args = [question, requestId, panelBytes, current, catalog, guard(latest), guard(resolve)];
    const menu = reportMenu(...args);
    const offer = focus(question, menu);
    check(saved.equals(wire(offer)));
    if (selection === EXPAND) return menu;
    const { prefix, suffix, rows } = offer;
    check(selection === null ||
      rows.some(row => [prefix, row, suffix].filter(Boolean).join(' ') === selection));
    return answerReport(wire(menu), selection, ...args);
  } catch {
    throw new Error(ERROR);
  }
}

/** Derive the short question from the host's fully checked menu. */
export function reportFocus(question, requestId, panelBytes, current, catalog, latest, resolve) {
  check(arguments.length === 7);
  return focus(question, reportMenu(question, requestId, panelBytes, current, catalog, latest, resolve));
}

/** Reopen every visible name only if the original question still applies. */
export function expandReport(focusBytes, question, requestId, panelBytes, current, catalog, latest, resolve) {
  check(arguments.length === 8);
  return reply(focusBytes, EXPAND, question, requestId, panelBytes, current, catalog, latest, resolve);
}

/** Confirm the exact full name shown on this screen, or null to decline. */
export function answerFocus(focusBytes, selection, question, requestId, panelBytes, current,
  catalog, latest, resolve) {
  check(arguments.length === 9);
  return reply(focusBytes, selection, question, requestId, panelBytes, current, catalog, latest, resolve);
}
