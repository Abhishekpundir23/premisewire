import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { _captureFromRows, encodeChallenge } from './challenge.mjs';
import { offerTable, prepareTable, verifyTable } from './interval-policy.mjs';
import { buildRunFeed } from './observer.mjs';
import { checkRollout, verifyRollout } from './rollout.mjs';

const caseId = 'build-10';
const sample = _captureFromRows({
  format: 'premisewire/github-checks/1', repository: 'example/paintbox',
  workflow_id: 84044, run_id: 7400200, sha: 'f7d03acf7cc17c67645c6317fc556a9113df2858',
  jobs: { Build: null, Unit: null },
}, { attempt: 1, status: 'completed', conclusion: 'success' },
[[7400200010, 'completed', 'success'], [7400200011, 'completed', 'success']]);
const feed = buildRunFeed({ caseId, samples: [sample] });
const outage = buildRunFeed({ caseId, samples: [sample, null] });
const recovered = buildRunFeed({ caseId, samples: [sample, null, sample] });
const opening = { case: caseId, revision: 1, fingerprint: sample.fingerprint, digest: feed.digest };
const goals = ['review.required', 'constructor', 'citation.reusable'];
const pin = value => createHash('sha256').update(value).digest('hex');
const files = new Map();

function policy(source, first) {
  const rego = pin(source);
  const lines = ['pwtable 1', 'rego ' + rego, 'facts current continuous citation',
    'goals ' + goals.join(' ')];
  for (let i = 0; i < 27; i++) {
    const key = i.toString(3).padStart(3, '0').replace(/./g, d => 'YNU'[d]);
    lines.push(key + ' ' + (i === 0 ? first : 'UCR'));
  }
  const raw = Buffer.from(lines.join('\n') + '\n');
  const artifact = pin(raw);
  files.set(artifact, raw);
  return { artifact, rego, goals };
}

const before = { case: caseId, expected: feed.digest, grant: 'both', reviewer: 'qa',
  epoch: 2, opening, table: policy('first', 'RSU') };
const after = { ...before, epoch: 3, table: policy('second', 'SSU') };
const notes = [
  { id: 'mixed', goals: [goals[2], goals[0]] },
  { id: 'unchanged', goals: [goals[1]] },
];
const host = { grant: 'both', before, after, prior_revision: 1, notes };
const load = digest => files.get(digest);
const stamp = offerTable(() => before, () => feed, load);
const args = [() => host, () => feed, load, () => stamp];

function renewal(note, target, history) {
  const next = offerTable(() => target, () => history, load);
  return pin('premisewire/note-renewal/1\n' + encodeChallenge({
    ...note, before: stamp.toString('hex'), after: next.toString('hex'),
  }) + '\n');
}

const result = { action: 'checked', case: caseId, reviewer: 'qa', epoch: 3,
  comparison: pin('premisewire/rollout/1\n' + encodeChallenge({ notes, before: stamp.toString('hex'),
    after: offerTable(() => after, () => feed, load).toString('hex') }) + '\n'),
  evidence_changed: false, notes: [
    { id: 'mixed', action: 'reopen', changes: [
      { goal: goals[0], before: 'refuted', after: 'supported' },
    ] },
    { id: 'unchanged', action: 'renew', changes: [], receipt: renewal(notes[1], after, feed) },
  ] };

test('only a note with a changed goal reopens, using raw or prepared tables', () => {
  for (const prepared of [false, true]) {
    const log = [];
    const inputs = [
      () => { log.push('auth'); return structuredClone(host); },
      () => { log.push('feed'); return Buffer.from(encodeChallenge(feed) + '\n'); },
      digest => {
        log.push(digest);
        const table = digest === before.table.artifact ? before.table : after.table;
        return prepared ? prepareTable(load(digest), table) : load(digest);
      },
      () => { log.push('stamp'); return new Uint8Array(stamp); },
    ];
    const sequence = ['auth', 'feed', 'auth', before.table.artifact, 'auth',
      after.table.artifact, 'auth', 'stamp', 'auth', 'auth'];
    assert.deepEqual(checkRollout(...inputs), result);
    assert.deepEqual(verifyRollout(result, ...inputs), result);
    assert.deepEqual(log, [...sequence, ...sequence]);
  }
});

test('identical answers renew every note but never accept a receipt for an earlier policy', () => {
  const target = { ...after, table: policy('source comment added', 'RSU') };
  const request = { ...host, after: target };
  const report = checkRollout(() => request, ...args.slice(1));
  assert.deepEqual(report.notes, notes.map(note => ({ id: note.id, action: 'renew',
    changes: [], receipt: renewal(note, target, feed) })));
  assert.notEqual(report.notes[0].receipt, report.notes[1].receipt);
  for (const proposal of [stamp, Buffer.from(report.notes[0].receipt, 'hex')]) {
    assert.throws(() => verifyTable(proposal, () => target, () => feed, load),
      /table delivery differs/);
  }
  assert.throws(() => verifyRollout(report, ...args), /rollout delivery differs/);
});

test('intervening evidence forces fresh comparisons in note order with an exact prior prefix', () => {
  const updated = { ...host, after: { ...after, expected: recovered.digest } };
  const checked = checkRollout(() => updated, () => recovered, load, () => stamp);
  assert.equal(checked.evidence_changed, true);
  assert.deepEqual(checked.notes, [
    { id: 'mixed', action: 'reopen', changes: [
      { goal: goals[2], before: 'unknown', after: 'refuted' },
      { goal: goals[0], before: 'refuted', after: 'unknown' },
    ] },
    { id: 'unchanged', action: 'reopen', changes: [
      { goal: goals[1], before: 'supported', after: 'conflict' },
    ] },
  ]);
  const old = { ...before, expected: outage.digest };
  const prior = offerTable(() => old, () => outage, load);
  const later = { ...updated, before: old, prior_revision: 2 };
  const rebuilt = checkRollout(() => later, () => recovered, load, () => prior);
  assert.ok(rebuilt.notes.every(n => n.action === 'renew'));
  let reads = 0;
  const read = () => { reads++; };
  for (const change of [{ prior_revision: 1 }, { prior_revision: 4 }, { before }]) {
    assert.throws(() => checkRollout(() => ({ ...later, ...change }), () => recovered, read, read));
  }
  assert.throws(() => checkRollout(() => updated, () => feed, read, read));
  const failed = _captureFromRows(sample, { attempt: 2, status: 'completed', conclusion: 'failure' },
    [[7400200020, 'completed', 'failure'], [7400200021, 'completed', 'success']]);
  const start = buildRunFeed({ caseId, samples: [failed] });
  const subject = { ...opening, fingerprint: failed.fingerprint, digest: start.digest };
  const invalid = { ...host, before: { ...before, opening: subject, expected: start.digest },
    after: { ...after, opening: subject, expected: start.digest } };
  assert.throws(() => checkRollout(() => invalid, () => start, read, read), /passing opening/);
  assert.equal(reads, 0);
});

test('the comparison covers unchanged subscriptions even when no renewals are issued', () => {
  const single = { ...host, notes: [notes[0]] };
  const other = { ...single, notes: [{ id: 'mixed', goals: [goals[1], goals[0]] }] };
  const first = checkRollout(() => single, ...args.slice(1));
  const second = checkRollout(() => other, ...args.slice(1));
  assert.deepEqual(first.notes, second.notes);
  assert.notEqual(first.comparison, second.comparison);
  assert.throws(() => verifyRollout(first, () => other, ...args.slice(1)), /rollout delivery differs/);
});

test('a withdrawal at any gate takes precedence over report and stamp mismatches', () => {
  for (const grant of ['none', 'receipt', 'status']) for (let stop = 1; stop <= 6; stop++) {
    let auth = 0, reads = 0;
    const denied = verifyRollout({},
      () => ++auth === stop ? { grant, get notes() { assert.fail(); } } : host,
      () => { reads++; return feed; }, digest => { reads++; return load(digest); },
      () => { reads++; return Buffer.alloc(32); });
    assert.deepEqual(denied, { action: 'deny' });
    assert.deepEqual([auth, reads], [stop, Math.min(stop - 1, 4)]);
  }
  const live = structuredClone(host);
  assert.deepEqual(checkRollout(() => live, () => feed, load, () => {
    live.notes[0].goals.reverse();
    return stamp;
  }), { action: 'deny' });
  assert.throws(() => checkRollout(...args.slice(0, 3), () => { throw new Error('stopped'); }),
    /stopped/);
  assert.deepEqual(checkRollout(...args), result);
});

test('only exact reports and live receipts verify, without invoking proposal getters', () => {
  let reads = 0;
  const read = () => { reads++; };
  for (const input of [null, Buffer.alloc(32), stamp.toString('hex'), stamp.subarray(1),
    new Uint16Array(16), Buffer.concat([stamp, Buffer.of(0)])]) {
    assert.throws(() => checkRollout(...args.slice(0, 3), () => input), /table delivery differs/);
  }
  for (const mutate of [
    r => { r.notes[1].receipt = stamp.toString('hex'); },
    r => { r.notes[0].changes[0].before = 'unknown'; },
    r => { r.notes[0].receipt = r.notes[1].receipt; },
    r => { r.notes.reverse(); },
    r => { r.evidence_changed = true; },
    r => { delete r.notes[1]; },
    r => { Object.defineProperty(r, 'notes', { get: read }); },
    r => { Object.defineProperty(r.notes[0], 'extra', { value: true }); },
    r => { r.notes = new Proxy(r.notes, { ownKeys: read }); },
  ]) {
    const report = structuredClone(result);
    mutate(report);
    assert.throws(() => verifyRollout(report, ...args), /rollout delivery differs/);
  }
  assert.equal(reads, 0);
});

test('reject malformed or ambiguous subscriptions before loading any records', () => {
  let reads = 0;
  const read = () => { reads++; };
  for (const bad of [
    null, new Proxy(host, { get: read }), { ...host, get notes() { return read(); } },
    { ...host, extra: true }, { ...host, grant: 'yes' },
    ...[0, 1.2, false, 257].map(prior_revision => ({ ...host, prior_revision })),
    ...[{ case: 'another' }, { grant: 'status' }, { reviewer: 'other' }, { epoch: 1 }, { epoch: 2 },
      { table: before.table }, { table: { ...after.table, goals: goals.toReversed() } },
      { opening: { ...opening, digest: pin('other') } },
    ].map(change => ({ ...host, after: { ...after, ...change } })),
    ...[[], [notes[0], notes[0]], [{ id: 'Bad', goals }], [{ ...notes[1], extra: 2 }],
      [{ id: 'a', goals: ['extra'] }], [{ id: 'a', goals: [] }],
      [{ id: 'a', goals: [goals[0], goals[0]] }], [notes[0], , notes[1]],
      [{ id: 'a', get goals() { return read(); } }],
      [{ id: 'a', goals: new Proxy(goals, { get: read }) }],
      Object.defineProperty([...notes], 0, { get: read }),
      Array.from({ length: 65 }, (_, i) => ({ id: 'n' + i, goals })),
    ].map(notes => ({ ...host, notes })),
  ]) assert.throws(() => checkRollout(() => bad, read, read, read));
  assert.equal(reads, 0);
  const full = Array.from({ length: 64 }, (_, i) => ({ id: 'n' + i, goals }));
  assert.equal(checkRollout(() => ({ ...host, notes: full }), ...args.slice(1)).notes.length, 64);
});
