import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { answerFocus, expandReport, reportFocus } from './report-focus.mjs';
import { answerReport, reportMenu } from './report-menu.mjs';
import { Writer } from './writer.mjs';

const wire = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(wire(value)).digest('hex');
const reject = run => assert.throws(run, e => e.constructor === Error &&
  e.message === 'Current report unavailable.' && !('cause' in e));
const names = ['North Air Delays', 'West Parcel Count', 'North Rail Delays', 'Lost Parcels'];

function fixture(labels = names) {
  const receiver = 'desk', goals = labels.map((_, i) => 'route' + i + '.pass');
  const policy = { name: 'routes', sources: { qa: goals }, rules: [] };
  const qa = new Writer({
    policy: new Journal({ policy, receiver }).policyId, sources: policy.sources, agent: 'qa',
  });
  const boundaries = [], records = new Map(), calls = [];
  function commit(...events) {
    boundaries.push({ kind: 'commit', events });
    return new Journal({ policy, receiver, boundaries, events: qa.packet().events });
  }
  const grants = goals.map((goal, i) => {
    const target = qa.assert('!' + goal, 'Pending inspection');
    const before = commit(target), generation = 1, reviewId = 'b'.repeat(32);
    const edit = {
      conversation: 'routes', stage: 'all', sequence: i + 1, writer: 'qa', target,
      request: 'Check route ' + i, replacement: goal, evidence: 'Rechecked',
    };
    const events = [qa.retract(target, edit.evidence), qa.assert(goal, edit.evidence)];
    const after = commit(...events), format = 'premisewire/correction-edit/1';
    const approval = {
      format, context: hash([format, reviewId, generation, edit]),
      before: before.pin, after: after.pin, goal, events, prior: 'refuted', status: 'supported',
    };
    const correction = hash(approval);
    records.set(correction, { before, after, edit, data: wire(approval), reviewId, generation });
    return { correction, goal, after: after.pin, generation: 2 };
  });
  const current = commit(qa.assert('!' + goals[0], 'Delayed again'));
  const state = { scope: 'correction-group', receiver, pin: current.pin, grants };
  const catalog = grants.map((g, i) => [g.correction, labels[i]]);
  catalog.splice(1, 0, [hash('withheld'), 'North Air Returns']);
  const latest = () => { calls.push('read'); return state; };
  const resolve = id => { calls.push(id); return records.get(id); };
  function packet() {
    const answers = state.grants.map(g => ({
      ...g, format: 'premisewire/correction-answer/1', receiver, pin: state.pin, at_edit: 'supported',
      status: g.goal === goals[0] ? 'conflict' : 'supported',
      support: 1, opposition: Number(g.goal === goals[0]),
    }));
    return wire({ format: 'premisewire/correction-group/1', receiver, pin: state.pin, answers });
  }
  const args = ['Show NORTH delays 📦', 'a'.repeat(32), packet(), current, catalog, latest, resolve];
  return { args, calls, state, packet, commit, qa };
}

function layout(labels, question) {
  const { args } = fixture(labels);
  const { prefix, suffix, rows, more } = reportFocus(question, ...args.slice(1));
  return [prefix, suffix, rows, more];
}

test('a short question omits neither the ticket nor a route back to every full name', () => {
  const { args, calls, state } = fixture();
  const offer = reportFocus(...args);
  assert.deepEqual(calls, ['read', ...state.grants.map(g => g.correction), 'read', 'read']);
  const full = reportMenu(...args);
  assert.deepEqual(offer, { format: 'premisewire/report-focus/1', ticket: full.ticket,
    prefix: 'North', suffix: 'Delays', rows: ['Air', 'Rail'], more: true });
  const bytes = new Uint8Array(wire(offer));
  assert.deepEqual(answerFocus(bytes, names[0], ...args),
    { label: names[0], status: 'conflict', support: 1, opposition: 1 });
  assert.equal(answerFocus(bytes, null, ...args), null);
  for (const choice of ['Air', 'NORTH AIR DELAYS', names[1], 'North Air Returns', 1, '1']) {
    reject(() => answerFocus(bytes, choice, ...args));
  }
  const expanded = expandReport(bytes, ...args);
  assert.deepEqual(expanded, full);
  assert.deepEqual(expanded.labels, names);
  for (const label of names) assert.equal(answerReport(wire(expanded), label, ...args).label, label);
  assert.equal(answerReport(wire(expanded), null, ...args), null);
  reject(() => answerReport(bytes, names[0], ...args));
  reject(() => answerFocus(wire(full), names[0], ...args));
});

test('distinct shared words, winning ties and posting size decide the host-ordered subset', () => {
  const labels = ['Blue Ship Arrival', 'Blue Port Arrival', 'Red Port Arrival',
    'Red Ship Arrival', 'Red Train Arrival', 'Other Stock Report'];
  assert.deepEqual(layout(labels, 'blue ship').at(2), ['Blue Ship', 'Blue Port']);
  assert.deepEqual(layout(labels, 'ship blue').at(2), ['Blue Ship', 'Red Ship']);
  assert.deepEqual(layout(labels, 'red ship').at(2), ['Blue Ship', 'Red Ship']);
  assert.deepEqual(layout(labels, 'BLUE blue Red').at(2), labels);
  assert.deepEqual(layout(labels, 'arrival').at(2), labels);
  assert.deepEqual(layout(labels, 'port train').at(2), labels);
  assert.deepEqual(layout(labels, '🧾').at(2), labels);
  const routes = ['K West Route', 'K South Route', 'Other Goods Report'];
  assert.deepEqual(layout(routes, 'K').at(2), routes);
  assert.deepEqual(layout(routes, 'k'), ['K', 'Route', ['West', 'South'], true]);
  const four = ['East Pier Boats', 'West Pier Lines', 'Pier Cargo', 'Third Pier', 'Railway Daily Log Book'];
  assert.deepEqual(layout(four, 'pier').at(2), four.slice(0, 4));
});

test('a shortened phrase must be unique across all visible names and preserve exact case', () => {
  const labels = ['Blue Bay Daily Count', 'Blue Bay Yearly Count', 'Lake DAILY Report', 'Stock List'];
  assert.deepEqual(layout(labels, 'bay'), ['Blue Bay', '', ['Daily Count', 'Yearly Count'], true]);
  labels[2] = 'Lake DailyNews Report';
  assert.deepEqual(layout(labels, 'bay'), ['Blue Bay', 'Count', ['Daily', 'Yearly'], true]);
  labels[1] = 'blue Bay Yearly Count';
  assert.deepEqual(layout(labels, 'bay'), ['', 'Count', ['Blue Bay Daily', 'blue Bay Yearly'], true]);
  assert.deepEqual(layout(['North Gate', 'North Gate Queue', 'Depot Maintenance Record List'], 'Gate'),
    ['', '', ['North Gate', 'North Gate Queue'], true]);
});

test('a singleton, a tied cost or a longer display keeps every original label', () => {
  for (const labels of [['Blue Sky'], ['Blue Sky', 'Blue Bus'], ['Blue Sky', 'Blue Bus', 'Queue'],
    ['Blue Sky', 'Blue Bus', 'Third Report Sheet']]) {
    const { args } = fixture(labels);
    args[0] = 'Blue';
    const offer = reportFocus(...args);
    assert.deepEqual(offer.rows, labels);
    assert.equal(offer.more, false);
    assert.equal(offer.prefix + offer.suffix, '');
    assert.deepEqual(expandReport(wire(offer), ...args), reportMenu(...args));
  }
  assert.deepEqual(layout(['Sales All East', 'Sales All West'], 'Inventory'),
    ['Sales All', '', ['East', 'West'], false]);
});

test('the exact canonical question is required even to decline or show all', () => {
  const { args } = fixture();
  const offer = reportFocus(...args), saved = wire(offer);
  for (const data of [Buffer.from(JSON.stringify(offer)), Buffer.from(saved + '\n'),
    wire({ ...offer, rows: offer.rows.toReversed() }), wire({ ...offer, more: false }),
    wire({ ...offer, prefix: 'South' }), wire({ ...offer, suffix: 'Schedules' }),
    wire({ ...offer, ticket: hash('new') }), wire({ ...offer, label: names[0] })]) {
    reject(() => expandReport(data, ...args));
    reject(() => answerFocus(data, null, ...args));
  }
  reject(() => expandReport(saved, 'Other question', ...args.slice(1)));
  reject(() => answerFocus(saved, null, args[0], 'd'.repeat(32), ...args.slice(2)));
  args[4].at(-1)[1] = 'Overdue Parcels';
  reject(() => expandReport(saved, ...args));
  reject(() => answerFocus(saved, names[0], ...args));
});

test('changing even an unshown grant invalidates expansion and confirmation', () => {
  const { args, state, packet, commit, qa } = fixture();
  const original = wire(reportFocus(...args));
  state.grants[1].generation++;
  args[2] = packet();
  const renewed = wire(reportFocus(...args));
  assert.notDeepEqual(renewed, original);
  reject(() => expandReport(original, ...args));
  reject(() => answerFocus(original, names[0], ...args));
  state.grants.pop();
  args[2] = packet();
  reject(() => expandReport(renewed, ...args));
  reject(() => answerFocus(renewed, null, ...args));
  const reduced = wire(reportFocus(...args));
  state.pin = commit(qa.assert('route1.pass', 'Further inspection')).pin;
  reject(() => expandReport(reduced, ...args));
  reject(() => answerFocus(reduced, names[0], ...args));
});

test('the second live decision is required for both release and decline', () => {
  for (const step of [4, 6]) for (const selection of [names[0], null]) {
    const { args, state } = fixture();
    const saved = wire(reportFocus(...args));
    let count = 0;
    args[5] = () => {
      if (++count === step) state.grants.at(-1).generation++;
      return state;
    };
    reject(() => answerFocus(saved, selection, ...args));
    assert.ok(count >= step);
  }
});

test('changes during callbacks withhold a reply through the last live check', () => {
  const { args } = fixture();
  const first = wire(reportFocus(...args));
  const count = names.length + 3;
  for (const step of [1, 2, count, count + 1, count + 2, 2 * count]) {
    for (const field of ['focus', 'panel', 'catalog']) {
      const saved = Buffer.from(first), panel = Buffer.from(args[2]), catalog = structuredClone(args[4]);
      let calls = 0;
      const watch = fn => (...values) => {
        const result = fn(...values);
        if (++calls === step) {
          if (field === 'focus') saved.fill(0);
          else if (field === 'panel') panel.fill(0);
          else catalog[1][1] = 'Changed';
        }
        return result;
      };
      const inputs = [args[0], args[1], panel, args[3], catalog, watch(args[5]), watch(args[6])];
      reject(() => answerFocus(saved, step % 2 ? names[2] : null, ...inputs));
      assert.equal(calls, step);
    }
  }
  const other = Buffer.from(first);
  reject(() => expandReport(other, ...args.slice(0, 6), id => {
    other.fill(0);
    return args[6](id);
  }));
});

test('invalid reply types, arity, sizes and host failures reveal no private details', () => {
  const { args, calls } = fixture();
  const saved = wire(reportFocus(...args));
  calls.length = 0;
  for (const data of [null, [], 'packet', Buffer.alloc(0), Buffer.alloc(4097)]) {
    reject(() => expandReport(data, ...args));
    reject(() => answerFocus(data, null, ...args));
  }
  reject(() => reportFocus(...args, false));
  reject(() => expandReport(saved, ...args, false));
  reject(() => answerFocus(saved, null, ...args, false));
  for (const invalid of [false, 1, undefined, Symbol('expand'), new String(names[0]), 'A'.repeat(65)]) {
    reject(() => answerFocus(saved, invalid, ...args));
  }
  for (const bad of [null, async () => {}, function* () {}, new Proxy(args[5], {})]) {
    reject(() => expandReport(saved, ...args.slice(0, 5), bad, args[6]));
    reject(() => answerFocus(saved, null, ...args.slice(0, 6), bad));
  }
  assert.deepEqual(calls, []);
  reject(() => reportFocus(...args.slice(0, 6), () => { throw new Error('Private lookup'); }));
  reject(() => expandReport(saved, ...args.slice(0, 5), () => { throw new Error('Secret'); }, args[6]));
});
