/** Verify a host-selected subset of complete sections as one ordinary group. */
import { isAsyncFunction, isGeneratorFunction, isProxy } from 'node:util/types';
import { _buildBytes, _buildSnapshot } from './build-review.mjs';
import { encodeChallenge as encode } from './challenge.mjs';
import { verifyCorrectionGroup } from './correction-group.mjs';
import { Journal } from './journal.mjs';

const ERROR = 'Current correction panel unavailable.';
const LIMIT = 32768;
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const callback = fn => typeof fn === 'function' && !isProxy(fn) && !isAsyncFunction(fn) &&
  !isGeneratorFunction(fn);

function check(ok) {
  if (!ok) throw new Error(ERROR);
}

function layout(sections) {
  const rows = _buildSnapshot(sections, LIMIT);
  check(Array.isArray(rows) && rows.length >= 1 && rows.length <= 32);
  const seen = new Set();
  for (const section of rows) {
    check(Array.isArray(section) && section.length && seen.size + section.length <= 32);
    for (const id of section) {
      check(digest(id) && !seen.has(id));
      seen.add(id);
    }
  }
  return rows;
}

// Only the host's grant selects approvals. Validate even the last section
// before looking up any of its predecessors.
function selection(rows, current, state) {
  check(state?.scope === 'correction-group' && state.receiver === current.receiver &&
    state.pin === current.pin && Object.keys(state).length === 4);
  const { grants } = state;
  check(Array.isArray(grants) && grants.length >= 1 && grants.length <= 32);
  for (const g of grants) {
    check(g && Object.keys(g).length === 4 && digest(g.correction) && digest(g.after) &&
      typeof g.goal === 'string' && g.goal.length <= 64 &&
      /^[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$/.test(g.goal) &&
      Number.isInteger(g.generation) && g.generation >= 1 && g.generation <= 2147483647);
  }
  let next = 0;
  for (const section of rows) {
    if (grants[next]?.correction !== section[0]) continue;
    for (const id of section) check(grants[next++]?.correction === id);
  }
  check(next === grants.length);
  return grants.map(g => g.correction);
}

/** Resolve each selected digest once and recheck the whole decision before and after replay. */
export function verifyCorrectionPanel(bytes, sections, current, latest, resolve) {
  try {
    check(arguments.length === 5 && !isProxy(current) && Journal.isJournal(current));
    check(callback(latest) && callback(resolve));
    const packet = _buildBytes(bytes, 'correction group');
    check(packet.length <= LIMIT);
    const rows = layout(sections), original = encode(rows);

    function invoke(fn, ...args) {
      const result = fn(...args);
      check(original === encode(_buildSnapshot(sections, LIMIT)) &&
        packet.equals(_buildBytes(bytes, 'correction group')));
      return result;
    }

    const opening = _buildSnapshot(invoke(latest), LIMIT);
    const ids = selection(rows, current, opening);
    const approvals = ids.map(id => {
      const approval = invoke(resolve, id);
      check(approval && typeof approval === 'object');
      return approval;
    });
    return verifyCorrectionGroup(packet, approvals, current, () => {
      const live = _buildSnapshot(invoke(latest), LIMIT);
      check(encode(live) === encode(opening));
      return live;
    });
  } catch {
    throw new Error(ERROR);
  }
}
