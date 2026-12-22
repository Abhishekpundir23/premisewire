import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { bookmarkBuildAnswer, refreshBuildAnswer, verifyBuildRefresh } from './build-refresh.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(packet(value)).digest('hex');

function checkout(attempt = 1) {
  const sample = n => _captureFromRows({
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40), jobs: { Unit: null, Build: null },
  }, { attempt, status: n === 2 ? 'completed' : 'in_progress', conclusion: n === 2 ? 'success' : null },
    [101, 102].map((id, i) => i + n >= 2 ? [id, 'completed', 'success'] : [id, 'queued', null]));
  const left = [sample(0), sample(1), sample(2)], right = [left[0], left[2]];
  const expected = pinBuild(left, right, { left_mode: 'commits' });
  const report = explainBuild(left, right, expected);
  return { left, right, expected, report, explanation: packet(report) };
}

function publication(report, revision, first) {
  const scope = { archive: 'qa-log', revision, explanation: hash(report) };
  const row = { format: 'premisewire/build-publications/1', ...scope, question: report.question, first };
  const grant = { format: 'premisewire/build-lookup/1', ...scope, record: hash(row) };
  const permission = { format: 'premisewire/build-archive/1', ...scope, target: 'd'.repeat(64) };
  const authority = { format: 'premisewire/build-authority/1', context: report.context,
    generation: revision + 1, permission, grant };
  return { row, grant, authority };
}

function opened(first = [101241, 101245], revision = 1) {
  const { left, right, expected, report, explanation } = checkout();
  const { row, grant, authority } = publication(report, revision, first);
  const original = [explanation, left, right, expected];
  const previous = packet(answerBuild(...original, grant, () => row));
  const bookmark = bookmarkBuildAnswer(previous, ...original, grant, () => row);
  return { args: [previous, ...original, bookmark], report, row, authority, bookmark };
}

test('verify before bookmarking and refresh the Python checkout fixture with one new read', () => {
  const { args, authority, row, bookmark } = opened();
  const [previous, ...inputs] = args.slice(0, 5);
  let reads = 0;
  const read = () => { reads++; return row; };
  assert.deepEqual(bookmarkBuildAnswer(previous, ...inputs, authority.grant, read), bookmark);
  assert.equal(reads, 1);
  assert.throws(() => bookmarkBuildAnswer(previous, ...inputs, authority.grant,
    () => ({ ...row, first: [3, 3] })));
  const events = [];
  function active() {
    events.push('authority');
    return authority;
  }
  function lookup(permit) {
    events.push(permit);
    permit.target = 'e'.repeat(64);
    return row;
  }
  const report = refreshBuildAnswer(...args, active, lookup);
  assert.equal(hash(report), '4ea0477b64a21dbad9698bbb7d0cb15d8ec8bf0f32f27e9d1cd67ebd41c0d904');
  assert.equal(report.status, 'current');
  assert.deepEqual(packet(report.current), previous);
  assert.deepEqual(events, ['authority', { ...authority.permission, target: 'e'.repeat(64) }, 'authority']);
  assert.equal(authority.permission.target, 'd'.repeat(64));
  assert.deepEqual(verifyBuildRefresh(new Uint8Array(packet(report)), ...args, active, lookup), report);
  assert.equal(events.length, 6);
  for (const text of ['Unit', 'qa-log', '101241', '101245', authority.permission.target]) {
    assert.ok(!encode(report).includes(text));
  }
});

test('all four old answers remain recognizable even after their permission is gone', () => {
  for (const first of [[2, 3], [4, 4], [9, 7], [null, null]]) {
    const { args, authority } = opened(first);
    const denied = { ...authority, grant: null, permission: null };
    let samples = 0, reads = 0;
    const result = refreshBuildAnswer(...args, () => { samples++; return denied; }, () => { reads++; });
    assert.equal(result.status, 'withdrawn');
    assert.equal(result.current, null);
    assert.equal(samples, 2);
    assert.equal(reads, 0);
  }
});

test('a new revision replaces the old packet even when the order stays the same', () => {
  const { args, report } = opened();
  for (const [first, answer, evidence] of [
    [[1, 3], 'before', 'same'], [[1, 1], 'together', 'different'], [[3, 1], 'after', 'different'],
    [[null, 3], null, 'uncertain'],
  ]) {
    const { authority, row } = publication(report, 2, first);
    const result = refreshBuildAnswer(...args, () => authority, () => row);
    assert.equal(result.status, 'replaced');
    assert.equal(result.current.answer, answer);
    assert.equal(result.current.updated.evidence, evidence);
    assert.equal(result.current.grant, hash(authority.grant));
    assert.deepEqual(verifyBuildRefresh(packet(result), ...args, () => authority, () => row), result);
    assert.notDeepEqual(packet(result.current), args[0]);
  }
});

test('another capture or attempt takes precedence over permissions and never opens a worker', () => {
  const { args } = opened([2, 3], 2);
  const [, , left, right] = args;
  const extra = [...right, right.at(-1)];
  const context = pinBuild(left, extra, { left_mode: 'commits' });
  for (const q of [explainBuild(left, extra, context), checkout(2).report]) {
    const { authority } = publication(q, 1, [1, 2]);
    for (const state of [authority, { ...authority, grant: null, permission: null }]) {
      let samples = 0, reads = 0;
      const refresh = refreshBuildAnswer(...args, () => { samples++; return state; }, () => { reads++; });
      assert.equal(samples, 2);
      assert.equal(reads, 0);
      assert.equal(refresh.status, 'recaptured');
      assert.equal(refresh.current, null);
    }
  }
});

test('authority changes withhold both fresh and unavailable answers', () => {
  for (const available of [true, false]) {
    const { args, authority, row } = opened();
    const opening = hash(authority);
    const report = refreshBuildAnswer(...args, () => authority, () => {
      authority.generation++;
      if (!available) throw new Error('private path');
      return row;
    });
    assert.deepEqual(report, {
      format: 'premisewire/build-refresh/1', bookmark: hash(args[5]), opening,
      closing: hash(authority), status: 'changed', current: null,
    });
    assert.throws(() => verifyBuildRefresh(packet(report), ...args, () => authority, () => row));
  }
  const { args, authority } = opened();
  const denied = { ...authority, permission: null, grant: null };
  const sequence = [denied, authority];
  let reads = 0;
  const result = refreshBuildAnswer(...args, () => sequence.shift(), () => { reads++; });
  assert.equal(result.status, 'changed');
  assert.equal(result.current, null);
  assert.equal(reads, 0);
  assert.equal(sequence.length, 0);
});

test('a bad or missing projection cannot revive the earlier answer', () => {
  const { args, authority, row } = opened();
  let forbidden = 0;
  const bad = () => { forbidden++; };
  for (const lookup of [
    null, async () => bad(), function* () { bad(); }, () => null,
    () => { throw new Error('private db'); }, () => ({ ...row, first: [8, 8] }),
    () => ({ ...row, revision: 99 }), () => ({ ...row, extra: 'x'.repeat(4096) }),
    () => Object.defineProperty({ ...row }, 'first', { get: bad }),
  ]) {
    let samples = 0;
    const result = refreshBuildAnswer(...args, () => { samples++; return authority; }, lookup);
    assert.equal(result.status, 'unavailable');
    assert.equal(result.current, null);
    assert.equal(samples, 2);
  }
  assert.equal(forbidden, 0);
});

test('reject mismatched grants and rollback at either authority read', () => {
  const { args, report, authority, row } = opened([1, 2], 2);
  const { permission, grant } = authority;
  for (const change of [
    publication(report, 1, [1, 2]).authority, publication(report, 2, [3, 4]).authority,
    { generation: 0 }, { generation: true }, { generation: Number.MAX_SAFE_INTEGER + 1 },
    { extra: 0 }, { format: 'unrecognized' }, { context: 'f'.repeat(65) },
    { permission: null }, { grant: null }, { permission: { ...permission, target: 'A'.repeat(64) } },
    { grant: { ...grant, extra: true } }, { grant: { ...grant, record: null } },
    { permission: { ...permission, revision: 3 } }, { permission: { ...permission, archive: 'z' } },
    { grant: { ...grant, explanation: hash(grant) } }, { extra: 'x'.repeat(4096) },
    { grant: { ...grant, archive: 'z' }, permission: { ...permission, archive: 'z' } },
  ]) {
    const invalid = { ...authority, ...change };
    for (const seq of [[invalid], [authority, invalid]]) {
      const expected = seq.length - 1;
      let reads = 0;
      assert.throws(() => refreshBuildAnswer(...args, () => seq.shift(), () => { reads++; return row; }));
      assert.equal(reads, expected);
    }
  }
});

test('verify the saved answer itself before consulting the current authority', () => {
  const { args, bookmark } = opened();
  const [bytes, ...original] = args.slice(0, 5);
  const old = JSON.parse(bytes);
  let calls = 0;
  const forbidden = () => { calls++; };
  for (const data of [
    Buffer.from(encode(old) + '\n'), packet({ ...old, updated: old.original }),
    packet({ ...old, answer: 'after' }), packet({ ...old, question: null }),
  ]) {
    const saved = { ...bookmark, answer: createHash('sha256').update(data).digest('hex') };
    assert.throws(() => refreshBuildAnswer(data, ...original, saved, forbidden, forbidden));
  }
  for (const change of [
    { answer: hash(bookmark) }, { archive: 'qa/log' }, { revision: false },
    { grant: hash(old) }, { format: '?' }, { extra: true },
  ]) {
    assert.throws(() => refreshBuildAnswer(bytes, ...original, { ...bookmark, ...change },
      forbidden, forbidden));
  }
  for (const invalid of [Buffer.alloc(0), Buffer.alloc(4097), '{}', new Int8Array(5)]) {
    assert.throws(() => refreshBuildAnswer(invalid, ...original, bookmark, forbidden, forbidden));
    assert.throws(() => verifyBuildRefresh(invalid, ...args, forbidden, forbidden));
  }
  assert.equal(calls, 0);
});

test('mutating an original input during any reader invalidates the refresh', () => {
  for (const stage of ['opening', 'lookup', 'closing']) {
    for (const change of [
      ([old]) => old.fill(0), ([, exp]) => exp.fill(0), ([, , left]) => left.reverse(),
      ([, , , right]) => right.push(right.at(-1)), ([, , , , expected]) => expected.attempt++,
      ([, , , , , saved]) => saved.revision++,
    ]) {
      const { args, authority, row } = opened();
      let samples = 0, reads = 0;
      assert.throws(() => refreshBuildAnswer(...args, () => {
        if (stage === (samples++ ? 'closing' : 'opening')) change(args);
        return authority;
      }, () => {
        reads++;
        if (stage === 'lookup') change(args);
        return row;
      }));
      assert.equal(reads, stage === 'opening' ? 0 : 1);
    }
  }
});

test('protect mutable answer bytes, exact packet encoding and private authority failures', () => {
  const { args, authority, row } = opened();
  const result = refreshBuildAnswer(...args, () => authority, () => row);
  const exact = packet(result);
  assert.throws(() => verifyBuildRefresh(exact, ...args, () => authority, () => { exact.fill(0); return row; }));
  for (const bytes of [Buffer.from(encode(result) + '\n'), packet({ ...result, status: 'withdrawn' }),
    packet({ ...result, current: null }), packet({ ...result, closing: hash(row) })]) {
    assert.throws(() => verifyBuildRefresh(bytes, ...args, () => authority, () => row));
  }
  let accessed = 0;
  const closed = () => { accessed++; return row; };
  const proxy = new Proxy(authority, { ownKeys: closed });
  const getter = Object.defineProperty({ ...authority }, 'context', { get: closed });
  for (const read of [() => proxy, () => getter, async () => closed(), function* () { closed(); }]) {
    assert.throws(() => refreshBuildAnswer(...args, read, closed));
  }
  assert.throws(() => refreshBuildAnswer(...args,
    () => { throw new Error('sensitive location'); }, closed), /^Error: Could not read the build authority$/);
  assert.equal(accessed, 0);
});
