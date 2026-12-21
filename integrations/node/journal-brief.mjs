/** Check an interval against host-supplied pins without copying evidence text. */
import { createHash } from 'node:crypto';
import { isUint8Array } from 'node:util/types';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { Watch } from './watch.mjs';

const LIMIT = 1024 * 1024;
const atom = term => term.replace(/^!/, '');

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function pins(options) {
  check(options && typeof options === 'object' &&
    [Object.prototype, null].includes(Object.getPrototypeOf(options)) &&
    Reflect.ownKeys(options).length === 2, 'Expected exactly two journal pins');
  const result = {};
  for (const key of ['since', 'target']) {
    const pin = Object.getOwnPropertyDescriptor(options, key)?.value;
    check(typeof pin === 'string' && /^[0-9a-f]{64}$/.test(pin), 'Expected a journal pin');
    result[key] = pin;
  }
  return result;
}

// Watch checked the entire graph. Visit every rule for either sign of the goal,
// including alternative paths that did not fire at these particular endpoints.
function dependencies(policy, goal) {
  const parents = new Map();
  for (const { head, body } of policy.rules) {
    const key = atom(head);
    if (!parents.has(key)) parents.set(key, []);
    parents.get(key).push(...body.map(atom));
  }
  const needed = new Set([goal]);
  for (const key of needed) {
    for (const parent of parents.get(key) ?? []) needed.add(parent);
  }
  return needed;
}

function citations(events, index, needed) {
  const added = new Set(), withdrawn = [];
  for (const id of events) {
    const event = index.get(id);
    if (event.kind === 'assert') {
      if (needed.has(atom(event.value))) added.add(id);
    } else if (needed.has(atom(index.get(event.value).value)) && !added.delete(event.value)) {
      // A fact added and withdrawn in one group changed neither endpoint.
      withdrawn.push({ id: event.value, by: id });
    }
  }
  withdrawn.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  return { added: [...added].sort(), withdrawn };
}

function describe(journal, goal, options) {
  check(Journal.isJournal(journal), 'Expected a checked local journal');
  const { since, target } = pins(options);
  const { watch, report } = Watch.replay(journal, [goal], { since, target });
  const { before, after, findings } = report.answers[goal];
  const receipt = createHash('sha256').update(encode(watch.receipt(goal))).digest('hex');

  const gaps = [];
  let first = null, firstVerdict = null, lastVerdict = null, status = before;
  for (const [i, step] of report.steps.entries()) {
    const at = i + 1;
    if (step.kind === 'gap') gaps.push(at);
    // A declared goal can be named "constructor".
    if (!Object.hasOwn(step.changes, goal)) continue;
    const { change, status: next } = step.changes[goal];
    const notice = { at, kind: step.kind, change, before: status, after: next };
    first ??= notice;
    if (change === 'verdict') {
      firstVerdict ??= notice;
      lastVerdict = notice;
    }
    status = next;
  }

  const changes = [];
  if (first) {
    const needed = dependencies(journal.policy, goal);
    const index = new Map(journal.events.map(event => [event.agent + ':' + event.seq, event]));
    // The three references already occur in chronological order and can coincide.
    for (const notice of new Set([first, firstVerdict, lastVerdict])) {
      if (!notice) continue;
      const { events } = report.steps[notice.at - 1];
      changes.push({ ...notice, ...citations(events, index, needed) });
    }
  }
  const outcome = before !== after ? 'changed' : firstVerdict ? 'returned' :
    gaps.length ? 'uncertain' : first ? 'evidence' : 'steady';
  return {
    format: 'premisewire/journal-brief/1', receiver: journal.receiver, goal,
    since, target, before, after, receipt, steps: report.steps.length, gaps,
    first: first?.at ?? null, first_verdict: firstVerdict?.at ?? null,
    last_verdict: lastVerdict?.at ?? null, outcome, findings, changes,
  };
}

/** Return the exact canonical UTF-8 message for this interval. */
export function decisionBrief(journal, goal, options) {
  check(arguments.length === 3, 'Expected journal, goal and pins');
  const bytes = Buffer.from(encode(describe(journal, goal, options)));
  check(bytes.length <= LIMIT, 'Journal brief exceeds size limit');
  return bytes;
}

/** Return a newly computed local result only if the entire received message matches. */
export function verifyBrief(data, journal, goal, options) {
  check(arguments.length === 4 && isUint8Array(data) && data.byteLength <= LIMIT,
    'Expected a journal brief of at most 1 MiB');
  const result = describe(journal, goal, options);
  check(Buffer.from(encode(result)).equals(data), 'Journal brief differs from verified history');
  return result;
}
