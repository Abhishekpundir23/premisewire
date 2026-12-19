import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { _captureFromRows, encodeChallenge } from './challenge.mjs';
import { decideTable, offerTable, prepareTable, verifyTable } from './interval-policy.mjs';
import { buildRunFeed } from './observer.mjs';

// First capture of experiments.interval.corpus.cases()[0], with a small
// rotating answer vector. Python generated the expected receipt independently.
const caseId = 'run-7400200';
const sample = _captureFromRows({
  format: 'premisewire/github-checks/1', repository: 'example/paintbox',
  workflow_id: 84044, run_id: 7400200, sha: 'f7d03acf7cc17c67645c6317fc556a9113df2858',
  jobs: { Build: null, Unit: null },
}, { attempt: 1, status: 'completed', conclusion: 'success' },
[[7400200010, 'completed', 'success'], [7400200011, 'completed', 'success']]);
const feed = buildRunFeed({ caseId, samples: [sample] });
const pin = bytes => createHash('sha256').update(bytes).digest('hex');
const rego = Buffer.from('package demo\n');
const goals = ['release.approved', 'constructor', 'hold', 'rerun.required'];
const statuses = ['conflict', 'unknown', 'refuted', 'supported'];
const values = ['yes', 'no', 'unknown'];
const facts = { current: 'yes', continuous: 'yes', citation: 'yes' };

function program(columns) {
  const lines = ['pwtable 1', 'rego ' + pin(rego), 'facts current continuous citation',
    'goals ' + columns.join(' ')];
  for (let i = 0; i < 27; i++) {
    const key = i.toString(3).padStart(3, '0').replace(/./g, d => 'YNU'[d]);
    lines.push(key + ' ' + columns.map((_, j) => 'CURS'[(i + j) % 4]).join(''));
  }
  return Buffer.from(lines.join('\n') + '\n');
}

const raw = program(goals);
const table = { artifact: pin(raw), rego: pin(rego), goals };
const opening = { case: caseId, revision: 1, fingerprint: sample.fingerprint, digest: feed.digest };
const host = { case: caseId, grant: 'both', expected: feed.digest, opening, table,
  reviewer: 'quality', epoch: 5 };
const answer = { ...facts, action: 'checked', case: caseId, digest: feed.digest, offset: 1,
  revision: 1, reviewer: 'quality', epoch: 5, opening, table,
  answers: goals.map((goal, i) => ({ goal, status: statuses[i] })) };
const stamp = Buffer.from('3454ba09645e2074961c79cce8ea5e1691cb01a5ed2f4d2e4ae4e9a3d01e4a17', 'hex');
const denied = { action: 'deny' };

function evaluate(bytes, input) {
  assert.equal(arguments.length, 2);
  assert.deepEqual(bytes, rego);
  assert.deepEqual(input, facts);
  return Object.fromEntries(goals.map((goal, i) => [goal, statuses[i]]));
}

test('all 27 combinations, 1–32 goals, isolated raw bytes, bindings and answers', () => {
  for (const columns of [['a'], goals, Array.from({ length: 32 },
    (_, i) => ('g' + i).padEnd(64, 'x'))]) {
    const source = program(columns);
    const binding = { artifact: pin(source), rego: pin(rego), goals: [...columns] };
    const handle = prepareTable(source, binding);
    assert.ok(Object.isFrozen(handle));
    source.fill(0);
    binding.goals.fill('replaced');
    let i = 0;
    for (const current of values) for (const continuous of values) for (const citation of values) {
      const input = { citation, continuous, current };
      const expected = Object.fromEntries(columns.map((key, j) => [key, statuses[(i + j) % 4]]));
      const result = handle.evaluate(input);
      assert.deepEqual(result, expected);
      result[columns[0]] = 'edited';
      assert.deepEqual(handle.evaluate(input), expected);
      i++;
    }
  }
});

test('raw table, prepared table and Rego agree on a fixed Python receipt and five checks', () => {
  for (const loader of [raw, prepareTable(raw, table), rego]) {
    const log = [];
    const args = [
      () => { log.push('authority'); return structuredClone(host); },
      () => { log.push('feed'); return Buffer.from(encodeChallenge(feed) + '\n'); },
      pin => { log.push(pin); return loader; },
      loader === rego ? evaluate : undefined,
    ];
    const expected = ['authority', 'feed', 'authority', loader === rego ? table.rego : table.artifact,
      'authority', 'authority', 'authority'];
    assert.deepEqual(decideTable(...args), answer);
    assert.deepEqual(offerTable(...args), stamp);
    assert.deepEqual(verifyTable(new Uint8Array(stamp), ...args), answer);
    assert.deepEqual(log, [...expected, ...expected, ...expected]);
  }
});

test('even a pinned artifact must have exact schema, rows, order, lengths and bytes', () => {
  const text = raw.toString();
  const lines = text.split('\n');
  const high = Buffer.from(raw);
  high[high.indexOf('CURS')] |= 128;
  for (const data of [
    high, text.replace('pwtable 1', 'pwtable 2'), text.replace(pin(rego), '0'.repeat(64)),
    text.replace('facts current', 'facts extra current'), text.replace('continuous citation',
      'citation continuous'), text.replace('constructor hold', 'hold constructor'),
    text.replace('YYY CURS', 'YYY CUR'), text.replace('YYY CURS', 'YYY CURSU'),
    text.replace('YYY CURS', 'YYY  CURS'), text.replace('NNN URSC', 'NNN URXC'),
    text.replace('UUU RSCU', 'UUU RSCu'), text.replace(lines[5], lines[4]),
    text.replace(lines[5] + '\n', ''), text + lines[4] + '\n',
    text.replace(lines[4] + '\n' + lines[5], lines[5] + '\n' + lines[4]),
    text.slice(0, -1), text + '\n', text.replaceAll('\n', '\r\n'), text + '\0',
    Buffer.alloc(4097),
  ]) {
    const invalid = Buffer.from(data);
    const binding = { ...table, artifact: pin(invalid) };
    assert.throws(() => prepareTable(invalid, binding));
    assert.throws(() => decideTable(() => ({ ...host, table: binding }), () => feed, () => invalid));
  }
  assert.throws(() => prepareTable(raw, { ...table, artifact: 'f'.repeat(64) }));
});

test('reject invalid binding or extra facts without invoking getters or proxy traps', () => {
  let reads = 0;
  const read = () => { reads++; };
  const handle = prepareTable(raw, table);
  const accessed = Object.defineProperty([...goals], 0, { get: read });
  for (const binding of [
    null, Object.create(table), new Proxy(table, { get: read }), { ...table, [Symbol()]: 1 },
    { ...table, get artifact() { return read(); } }, { ...table, rego: table.rego.toUpperCase() },
    { ...table, artifact: 'z'.repeat(64) }, { ...table, extra: 1 },
    ...[[], ['a', 'a'], [1], [null], ['a', , 'c'], ['!g'], ['a'.repeat(65)], accessed,
      new Proxy(goals, { get: read }), Array.from({ length: 33 }, (_, i) => 'g' + i)]
      .map(goals => ({ ...table, goals })),
  ]) {
    assert.throws(() => prepareTable(raw, binding));
    assert.throws(() => offerTable(() => ({ ...host, table: binding }), read, read));
  }
  for (const bad of [
    null, {}, Object.create(facts), new Proxy(facts, { get: read }), { ...facts, [Symbol()]: 1 },
    { ...facts, extra: true }, { ...facts, get current() { return read(); } },
    { ...facts, citation: false }, { ...facts, current: 'unknown ' }, { ...facts, continuous: 'Y' },
  ]) assert.throws(() => handle.evaluate(bad));
  assert.equal(reads, 0);
});

test('a prepared handle must be authentic and match every approved column and digest', () => {
  const handle = prepareTable(raw, table);
  let reads = 0;
  const read = () => { reads++; };
  for (const fake of [
    null, {}, Object.create(handle), { ...handle }, new Proxy(handle, { get: read }),
    { get evaluate() { return read(); } }, new Uint16Array(raw), raw.toString(),
  ]) assert.throws(() => decideTable(() => host, () => feed, () => fake));
  assert.equal(reads, 0);
  for (const change of [{ artifact: '0'.repeat(64) }, { rego: '0'.repeat(64) },
    { goals: goals.toReversed() }]) {
    const updated = { ...host, table: { ...table, ...change } };
    assert.throws(() => offerTable(() => updated, () => feed, () => handle), /Prepared table/);
  }
  const result = decideTable(() => host, () => feed, () => handle);
  result.table.goals.pop();
  result.opening.revision++;
  assert.deepEqual(offerTable(() => host, () => feed, () => handle), stamp);
});

test('a prepared table never carries a grant, and a withdrawal overrides a mismatch', () => {
  const handle = prepareTable(raw, table);
  for (const grant of ['none', 'receipt', 'status']) for (const stop of [1, 2, 3, 4, 5]) {
    for (const operation of [offerTable, decideTable, verifyTable.bind(null, stamp),
      verifyTable.bind(null, Buffer.alloc(32))]) {
      let reads = 0, feeds = 0, policies = 0;
      const result = operation(() => ++reads === stop ? { grant } : host,
        () => { feeds++; return feed; }, () => { policies++; return handle; });
      assert.deepEqual(result, operation === offerTable ? null : denied);
      assert.deepEqual([reads, feeds, policies], [stop, Number(stop > 1), Number(stop > 2)]);
    }
  }
  for (const change of [
    h => { h.epoch++; }, h => { h.table.goals.reverse(); }, h => { h.opening.revision++; },
    h => { h.table.artifact = 'a'.repeat(64); }, h => { h.table.rego = 'a'.repeat(64); },
  ]) {
    const updated = structuredClone(host);
    assert.deepEqual(decideTable(() => updated, () => feed, () => { change(updated); return handle; }),
      denied);
    const changed = structuredClone(host);
    assert.equal(offerTable(() => changed, () => feed, () => rego,
      () => { change(changed); return null; }), null);
  }
});

test('different domains, evidence, epochs or source revisions invalidate equal statuses', () => {
  const args = [() => host, () => feed, () => prepareTable(raw, table)];
  const mismatch = /table delivery differs/;
  for (const label of ['review-contract', 'policy-queue']) {
    const other = createHash('sha256').update('premisewire/' + label + '/1\n')
      .update(encodeChallenge(answer)).update('\n').digest();
    assert.throws(() => verifyTable(other, ...args), mismatch);
  }
  const next = buildRunFeed({ caseId, samples: [sample, null, sample] });
  for (const change of [{ epoch: 6 }, { reviewer: 'new' }, { expected: next.digest }]) {
    assert.throws(() => verifyTable(stamp, () => ({ ...host, ...change }),
      () => change.expected ? next : feed, args[2]), mismatch);
  }
  const newSource = raw.toString().replace(table.rego, pin('alternate policy'));
  const revised = { ...table, rego: pin('alternate policy'), artifact: pin(newSource) };
  const newer = [() => ({ ...host, table: revised }), () => feed, () => Buffer.from(newSource)];
  assert.deepEqual(decideTable(...newer).answers, answer.answers);
  assert.throws(() => verifyTable(stamp, ...newer), mismatch);
  const other = { ...host, table: { ...table, artifact: '0'.repeat(64) } };
  assert.throws(() => verifyTable(stamp, () => other, () => feed, () => rego, evaluate), mismatch);
});
