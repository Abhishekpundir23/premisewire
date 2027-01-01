import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { encodeChallenge as encode } from './challenge.mjs';
import { Journal } from './journal.mjs';
import { reportMenu, answerReport } from './report-menu.mjs';
import { Writer } from './writer.mjs';

const wire = value => Buffer.from(encode(value));
const sha = data => createHash('sha256').update(data).digest('hex');
const reject = run => assert.throws(run, error => error.constructor === Error &&
  error.message === 'Current report unavailable.' && !('cause' in error));

function fixture() {
  const question = 'Where is my shipment? 📦', request = 'c'.repeat(32), receiver = 'desk';
  const goals = ['air.pass', 'internal.pass', 'rail.pass'];
  const policy = { name: 'reports', sources: { qa: goals }, rules: [] };
  const qa = new Writer({
    policy: new Journal({ policy, receiver }).policyId, sources: policy.sources, agent: 'qa',
  });
  const boundaries = [], records = new Map(), calls = [];
  function commit(...events) {
    boundaries.push({ kind: 'commit', events });
    return new Journal({ policy, receiver, boundaries, events: qa.packet().events });
  }
  const grants = goals.map((goal, i) => {
    const target = qa.assert('!' + goal, 'Unpublished note');
    const before = commit(target), generation = 1, reviewId = 'a'.repeat(32);
    const edit = {
      conversation: 'shipment', stage: 'all', sequence: i + 1, writer: 'qa', target,
      request: 'Check delivery ' + i, replacement: goal, evidence: 'Corrected note',
    };
    const events = [qa.retract(target, edit.evidence), qa.assert(goal, edit.evidence)];
    const after = commit(...events), format = 'premisewire/correction-edit/1';
    const data = wire({
      format, context: sha(wire([format, reviewId, generation, edit])),
      before: before.pin, after: after.pin, goal, events, prior: 'refuted', status: 'supported',
    });
    const correction = sha(data);
    records.set(correction, { before, after, edit, data, reviewId, generation });
    return { correction, goal, after: after.pin, generation: 4 };
  });
  const labels = ['Air Parcels', 'Internal Routes', 'Rail Cargo'];
  const catalog = grants.map((g, i) => [g.correction, labels[i]]);
  const current = commit(qa.assert('!rail.pass', 'Disputed delivery')), pin = current.pin;
  const state = { scope: 'correction-group', receiver, pin, grants: [grants[0], grants[2]] };
  const latest = () => { calls.push('read'); return state; };
  const resolve = id => { calls.push(id); return records.get(id); };
  function packet() {
    const answers = state.grants.map(g => ({
      ...g, format: 'premisewire/correction-answer/1', receiver, pin, at_edit: 'supported',
      status: g.goal === 'rail.pass' ? 'conflict' : 'supported',
      support: 1, opposition: Number(g.goal === 'rail.pass'),
    }));
    return wire({ format: 'premisewire/correction-group/1', receiver, pin, answers });
  }
  const panel = packet();
  return { question, request, panel, state, packet, catalog, calls, commit, qa,
    args: [question, request, panel, current, catalog, latest, resolve] };
}

test('menu binds the question and current panel but carries only visible names and a ticket', () => {
  const { args, question, request, panel, catalog, calls } = fixture();
  const labels = ['Air Parcels', 'Rail Cargo'];
  const context = { format: 'premisewire/report-context/1', labels, panel: sha(panel), question, request };
  const menu = reportMenu(...args);
  assert.deepEqual(menu, { format: 'premisewire/report-menu/1', labels, ticket: sha(JSON.stringify(context)) });
  const sequence = ['read', catalog[0][0], catalog[2][0], 'read', 'read'];
  assert.deepEqual(calls.splice(0), sequence);
  const bytes = new Uint8Array(wire(menu));
  assert.deepEqual(answerReport(bytes, labels[1], ...args),
    { label: labels[1], status: 'conflict', support: 1, opposition: 1 });
  assert.deepEqual(calls.splice(0), sequence);
  assert.deepEqual(answerReport(bytes, labels[0], ...args),
    { label: labels[0], status: 'supported', support: 1, opposition: 0 });
  assert.equal(answerReport(bytes, null, ...args), null);
  assert.deepEqual(calls, [...sequence, ...sequence]);
});

test('the question limit counts UTF-8 bytes and forbids controls and lone surrogates', () => {
  const { args, calls } = fixture();
  for (const question of [null, 1, '', '  ', 'a\tb', 'q\n', '\x7f', 'a\x80', 'a\x9f',
    '\ud800', 'x'.repeat(513), '📦'.repeat(128) + '?']) {
    reject(() => reportMenu(question, ...args.slice(1)));
  }
  for (const request of [null, 'F'.repeat(32), 'a'.repeat(31), 'g'.repeat(32), '0'.repeat(32) + '\n']) {
    reject(() => reportMenu(args[0], request, ...args.slice(2)));
  }
  assert.deepEqual(calls, []);
  const limit = reportMenu('📦'.repeat(128), ...args.slice(1));
  assert.match(limit.ticket, /^[a-f0-9]{64}$/);
  const composed = reportMenu('Café', ...args.slice(1));
  reject(() => answerReport(wire(composed), null, 'Cafe\u0301', ...args.slice(1)));
});

test('catalog validation includes unavailable labels and runs before either host callback', () => {
  const { args, catalog, calls } = fixture();
  const [id] = catalog[1];
  const withRow = row => [catalog[0], row, catalog[2]];
  const many = Array.from({ length: 30 }, (_, i) => [sha(String(i)), 'Extra ' + i]);
  const accessor = Object.defineProperty([id, 'Secret'], 1, { get: args[5] });
  const invalid = [[], null, new Proxy(catalog, {}), [catalog[0], catalog[0]], [new Array(2)],
    [...catalog, ...many], withRow(accessor), withRow([id]), withRow([id, 'X', 3]),
    withRow([id.toUpperCase(), 'X']), withRow([id.slice(1), 'X']), withRow([id, 'air PARCELS'])];
  for (const label of [null, {}, '', 'a'.repeat(65), ' A', 'A ', 'A  A', 'A\n', 'A/B', 'É']) {
    invalid.push(withRow([id, label]));
  }
  for (const rows of invalid) {
    reject(() => reportMenu(...args.slice(0, 4), rows, ...args.slice(5)));
  }
  assert.deepEqual(calls, []);
  const max = [...catalog, ...many.slice(0, 29)];
  max[0][1] = 'Z'.repeat(64);
  assert.deepEqual(reportMenu(...args.slice(0, 4), max, ...args.slice(5)).labels,
    ['Z'.repeat(64), 'Rail Cargo']);
});

test('only the exact canonical menu and a trusted visible label can release a result', () => {
  const { args, catalog } = fixture();
  const menu = reportMenu(...args), bytes = wire(menu);
  for (const selection of ['Internal Routes', 'rail.pass', 'AIR PARCELS', 'Air Parcels ', '', 0,
    undefined, false, [], {}, new String('Rail Cargo')]) {
    reject(() => answerReport(bytes, selection, ...args));
  }
  const reordered = Buffer.from(JSON.stringify({ labels: menu.labels, ...menu }));
  for (const data of [reordered, Buffer.from(bytes + '\n'), wire({ ...menu, extra: true }),
    wire({ ...menu, labels: menu.labels.toReversed() }), wire({ ...menu, ticket: sha(bytes) })]) {
    for (const choice of [null, 'Rail Cargo']) reject(() => answerReport(data, choice, ...args));
  }
  reject(() => answerReport(bytes, 'Rail Cargo', 'Other question', ...args.slice(1)));
  reject(() => answerReport(bytes, null, args[0], 'd'.repeat(32), ...args.slice(2)));
  catalog[0][1] = 'Other Label';
  reject(() => answerReport(bytes, 'Rail Cargo', ...args));
});

test('a renewed panel changes the ticket even when the label and verdict are unchanged', () => {
  const { args, state, packet, commit, qa } = fixture();
  const menu = reportMenu(...args), bytes = wire(menu);
  state.grants[0].generation++;
  reject(() => answerReport(bytes, null, ...args));
  args[2] = packet();
  const fresh = reportMenu(...args);
  assert.deepEqual(fresh.labels, menu.labels);
  assert.notEqual(fresh.ticket, menu.ticket);
  reject(() => answerReport(bytes, 'Rail Cargo', ...args));
  state.grants.shift();
  args[2] = packet();
  reject(() => answerReport(wire(fresh), 'Rail Cargo', ...args));
  const remaining = reportMenu(...args);
  assert.deepEqual(remaining.labels, ['Rail Cargo']);
  state.pin = commit(qa.assert('air.pass', 'New observation')).pin;
  reject(() => answerReport(wire(remaining), 'Rail Cargo', ...args));
});

test('grant changes at either later sample withhold even a pending decline', () => {
  for (const step of [2, 3]) for (const answer of [null, 'Air Parcels']) {
    const { args, state } = fixture();
    const menu = wire(reportMenu(...args));
    let calls = 0;
    args[5] = () => {
      if (++calls === step) state.grants.pop();
      return state;
    };
    reject(() => answerReport(menu, answer, ...args));
    assert.equal(calls, step);
  }
});

test('catalog, panel and menu mutations during any host callback cancel the choice', () => {
  for (const step of [1, 2, 3, 4, 5]) for (const field of ['catalog', 'panel', 'menu']) {
    const { args, catalog, panel } = fixture();
    const bytes = wire(reportMenu(...args));
    let calls = 0;
    const watch = fn => (...inputs) => {
      const result = fn(...inputs);
      if (++calls === step) {
        if (field === 'catalog') catalog[1][1] = 'Updated Label';
        else if (field === 'panel') panel.fill(0);
        else bytes.fill(0);
      }
      return result;
    };
    reject(() => answerReport(bytes, 'Air Parcels', ...args.slice(0, 5), ...args.slice(5).map(watch)));
    assert.equal(calls, step);
  }
});

test('invalid limits, arity and callback types are rejected without private details', () => {
  const { args, calls } = fixture();
  const bytes = wire(reportMenu(...args));
  calls.length = 0;
  for (const bad of [null, [], 'packet', Buffer.alloc(0), Buffer.alloc(4097)]) {
    reject(() => answerReport(bad, null, ...args));
  }
  reject(() => reportMenu(...args, null));
  reject(() => answerReport(bytes, null, ...args, 3));
  reject(() => reportMenu(...args.slice(0, 2), Buffer.alloc(32769), ...args.slice(3)));
  for (const bad of [null, async () => {}, function* () {}, new Proxy(args[5], {})]) {
    reject(() => reportMenu(...args.slice(0, 5), bad, args[6]));
    reject(() => reportMenu(...args.slice(0, 6), bad));
  }
  assert.deepEqual(calls, []);
  reject(() => reportMenu(...args.slice(0, 6), () => { throw new Error('Internal path'); }));
});
