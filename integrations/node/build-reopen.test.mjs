import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { answerBuildFollowup, planBuildFollowup } from './build-followup.mjs';
import {
  bookmarkBuildFollowup, refreshBuildFollowup, verifyBuildFollowupRefresh,
} from './build-reopen.mjs';
import { pinBuild } from './build-review.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const hash = value => createHash('sha256').update(packet(value)).digest('hex');

function captures(width, each = false) {
  const names = ['Build', 'Unit', 'Web'].slice(0, width);
  const base = {
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40),
    jobs: Object.fromEntries(names.map(name => [name, null])),
  };
  const steps = each ? [0, 1, 2, 3] : [0, width];
  return steps.map(n => _captureFromRows(base, {
    attempt: 1, status: n === width ? 'completed' : 'in_progress',
    conclusion: n === width ? 'success' : null,
  }, names.map((_, i) => [101 + i, i < n ? 'completed' : 'queued', i < n ? 'success' : null])));
}

function issue(context, question, first, revision = 2) {
  const archive = question.question.side === 'left' ? 'qa-log' : 'release-log';
  const scope = { archive, revision, explanation: hash(question) };
  const row = {
    format: 'premisewire/build-publications/1', ...scope, question: question.question, first,
  };
  const grant = { format: 'premisewire/build-lookup/1', ...scope, record: hash(row) };
  const permission = { format: 'premisewire/build-archive/1', ...scope, target: hash([archive, revision]) };
  const state = { format: 'premisewire/build-authority/1', generation: revision + 3, context, permission, grant };
  return { row, state };
}

function fixture(shared = false) {
  const width = shared ? 3 : 2;
  const left = captures(width), right = captures(width, shared);
  const expected = pinBuild(left, right);
  const report = explainBuild(left, right, expected);
  const first = issue(report.context, report, [107641, 107642]);
  const request = [packet(report), left, right, expected, first.state.grant, () => first.row];
  const prior = answerBuild(...request);
  const plan = planBuildFollowup(packet(prior), ...request);
  const second = issue(report.context, plan, shared ? [107642, 107643] : [1, 2]);
  const reply = answerBuildFollowup(packet(plan), packet(prior), ...request,
    second.state.grant, () => second.row);
  const states = { format: 'premisewire/build-followup-authority/1', first: first.state, second: second.state };
  const original = [packet(reply), packet(plan), packet(prior), packet(report), left, right, expected];
  const readers = [() => states, () => first.row, () => second.row];
  const bookmark = bookmarkBuildFollowup(...original, ...readers);
  return {
    original, args: [...original, bookmark], bookmark, states, first: first.row, second: second.row,
    report, plan, prior, reply,
  };
}

function check(f, status, order) {
  let calls = '';
  function active() {
    assert.equal(arguments.length, 0);
    calls += 'A';
    return f.states;
  }
  function reader(key, id) {
    return function (permission) {
      calls += id;
      assert.equal(arguments.length, 1);
      assert.deepEqual(permission, f.states[key].permission);
      permission.target = 'x';
      return f[key];
    };
  }
  const readers = [active, reader('first', '1'), reader('second', '2')];
  const result = refreshBuildFollowup(...f.args, ...readers);
  assert.equal(calls, order);
  assert.equal(result.status, status);
  assert.deepEqual(result.samples, Array.from(order.matchAll(/A/g), () => hash(f.states)));
  assert.equal(result.bookmark, hash(f.bookmark));
  assert.equal(result.first !== null, status === 'replan');
  assert.equal(result.current !== null, ['current', 'replaced'].includes(status));
  calls = '';
  assert.deepEqual(verifyBuildFollowupRefresh(new Uint8Array(packet(result)), ...f.args, ...readers), result);
  assert.equal(calls, order);
  return result;
}

test('accept and reopen both questions with a permission sample between each archive read', () => {
  for (const shared of [false, true]) {
    const f = fixture(shared);
    const events = [];
    const authority = () => { events.push('A'); return f.states; };
    const one = () => { events.push('1'); return f.first; };
    const two = () => { events.push('2'); return f.second; };
    const saved = bookmarkBuildFollowup(...f.original, authority, one, two);
    assert.deepEqual(saved, f.bookmark);
    assert.equal(events.join(''), 'A1A2A1A');
    assert.equal(f.plan.question.side === f.report.question.side, shared);
    const result = check(f, 'current', 'A1A2A1A');
    assert.deepEqual(result.current, f.reply);
    for (const hidden of ['qa-log', 'release-log', '107641', f.states.first.permission.target,
      f.states.second.grant.record]) assert.ok(!encode(result).includes(hidden));
    f.states.second.generation++;
    assert.notDeepEqual(f.states, f.bookmark.authority);
    assert.deepEqual(check(f, 'current', 'A1A2A1A').current, f.reply);
    assert.throws(() => verifyBuildFollowupRefresh(packet(result), ...f.args, authority, one, two));
  }
});

test('a second revision replaces the result, including when it loses a position', () => {
  for (const [positions, expected] of [
    [[1, 1], 'different'], [[4, 2], 'different'], [[2, 3], 'same'], [[null, 4], 'uncertain'],
  ]) {
    const f = fixture();
    const update = issue(f.report.context, f.plan, positions, 3);
    f.states.second = update.state;
    f.second = update.row;
    const result = check(f, 'replaced', 'A1A2A1A');
    assert.equal(result.current.updated.evidence, expected);
    assert.equal(result.current.grant, hash(update.state.grant));
    assert.notDeepEqual(result.current, f.reply);
  }
});

test('a replacement first record retires the plan without consulting the second journal', () => {
  for (const shared of [false, true]) {
    for (const positions of [[1, 1], [3, 1], [107641, 107642], [1, null]]) {
      const f = fixture(shared);
      const update = issue(f.report.context, f.report, positions, 3);
      f.states.first = update.state;
      f.first = update.row;
      const result = check(f, 'replan', 'A1A');
      assert.equal(result.first.grant, hash(update.state.grant));
      assert.equal(result.first.answer, positions[1] === null ? null :
        positions[0] === positions[1] ? 'together' : positions[0] > positions[1] ? 'after' : 'before');
      const second = issue(f.report.context, { ...f.plan, first: hash(result.first) }, [9, 9], 3);
      f.states.second = second.state;
      assert.deepEqual(check(f, 'replan', 'A1A').first, result.first);
    }
  }
});

test('withdrawal or recapture at either desk suppresses both calls and all findings', () => {
  for (const key of ['first', 'second']) {
    const f = fixture();
    f.states[key] = { ...f.states[key], grant: null, permission: null };
    check(f, 'withdrawn', 'A');
    f.states[key].context = 'c'.repeat(64);
    check(f, 'recaptured', 'A');
    assert.throws(() => bookmarkBuildFollowup(...f.original, () => f.states, null, null));
  }
});

test('changing either generation stops on the next sample, even after a read error', () => {
  for (const key of ['first', 'second']) {
    for (const at of [1, 2, 3]) {
      for (const fail of [false, true]) {
        const f = fixture();
        const before = hash(f.states);
        let reads = 0;
        const reader = row => () => {
          if (++reads === at) {
            f.states[key].generation++;
            if (fail) throw new Error('private path');
          }
          return row;
        };
        const result = refreshBuildFollowup(...f.args, () => f.states, reader(f.first), reader(f.second));
        assert.equal(reads, at);
        assert.deepEqual(result, {
          format: 'premisewire/build-followup-refresh/1', bookmark: hash(f.bookmark),
          samples: [...Array(at).fill(before), hash(f.states)], status: 'changed',
          first: null, current: null,
        });
      }
    }
  }
});

test('a read error or substituted row stops after the matching closing authority check', () => {
  for (const at of [1, 2, 3]) {
    for (const failure of ['exception', 'revision', 'missing', 'oversize']) {
      const f = fixture();
      let reads = 0, samples = 0;
      function reader(row) {
        return () => {
          if (++reads !== at) return row;
          if (failure === 'exception') throw new Error('private path');
          if (failure === 'missing') return null;
          if (failure === 'oversize') return { ...row, extra: 'x'.repeat(4096) };
          return { ...row, revision: 17 };
        };
      }
      const active = () => { samples++; return f.states; };
      const result = refreshBuildFollowup(...f.args, active, reader(f.first), reader(f.second));
      assert.equal(result.status, 'unavailable');
      assert.equal(result.first, null);
      assert.equal(result.current, null);
      assert.equal(reads, at);
      assert.equal(samples, at + 1);
    }
  }
});

test('a bookmark requires a stable, matching answer chain', () => {
  for (const at of [1, 2, 3]) {
    const f = fixture();
    let reads = 0;
    const reader = row => () => {
      if (++reads === at) f.states.second.generation++;
      return row;
    };
    assert.throws(() => bookmarkBuildFollowup(...f.original, () => f.states,
      reader(f.first), reader(f.second)));
    assert.equal(reads, at);
  }
  // Even a correctly pinned second row cannot move a job already
  // witnessed in the first row from the very same journal revision.
  const shared = fixture(true);
  const conflicting = issue(shared.report.context, shared.plan, [107643, 107644]);
  shared.states.second = conflicting.state;
  shared.original[0] = packet({ ...shared.reply, grant: hash(conflicting.state.grant) });
  assert.throws(() => bookmarkBuildFollowup(...shared.original,
    () => shared.states, () => shared.first, () => conflicting.row));
  for (let i = 0; i <= 3; i++) {
    const f = fixture();
    f.original[i][3] ^= 1;
    let reads = 0;
    const bad = () => { reads++; };
    assert.throws(() => bookmarkBuildFollowup(...f.original, bad, bad, bad));
    assert.equal(reads, 0);
  }
});

test('reject split journals, rollback, in-place retargeting and wrong plan before reading', () => {
  const f = fixture(true);
  let reads = 0;
  const bad = () => { reads++; };
  const both = structuredClone(f.states);
  both.second.permission.target = 'b'.repeat(64);
  assert.throws(() => bookmarkBuildFollowup(...f.original, () => both, bad, bad));
  const newer = issue(f.report.context, f.plan, [107642, 107644], 3);
  assert.throws(() => refreshBuildFollowup(...f.args,
    () => ({ ...f.states, second: newer.state }), bad, bad));
  for (const key of ['first', 'second']) {
    const state = f.states[key];
    const request = key === 'first' ? f.report : f.plan;
    const inPlace = issue(f.report.context, request, [4, 1]);
    const advance = issue(f.report.context, request, [1, 2], 3);
    for (const replacement of [
      { ...state, generation: state.generation - 1 },
      { ...state, generation: 9, permission: { ...state.permission, target: 'f'.repeat(64) } },
      { ...inPlace.state, generation: 9 },
      { ...advance.state, generation: state.generation },
      { ...issue(f.report.context, request, [3, 4], 1).state, generation: 9 },
      { ...state, grant: null },
      { ...state, extra: false },
      { ...state, generation: true },
      { ...state, context: 'invalid' },
      issue(f.report.context, { ...request, extra: 5 }, [1, 3], 3).state,
    ]) {
      assert.throws(() => refreshBuildFollowup(...f.args,
        () => ({ ...f.states, [key]: replacement }), bad, bad));
    }
  }
  assert.equal(reads, 0);
});

test('malformed protected inputs and a substituted bookmark fail before any permission check', () => {
  let calls = 0;
  const bad = () => { calls++; };
  for (const mutate of [
    f => { f.bookmark.extra = true; },
    f => { f.bookmark.first = f.bookmark.answer; },
    f => { f.bookmark.authority.first.grant.record = 'c'.repeat(64); },
    f => { f.bookmark.authority.second.permission = null; },
    f => { f.bookmark.authority.second.grant.record = 'a'.repeat(64); },
    f => { f.args[0] = Buffer.alloc(4097); },
    f => { f.args[1] = Buffer.alloc(0); },
    f => { f.args[2] = Buffer.from('x'); f.bookmark.first = createHash('sha256').update(f.args[2]).digest("hex"); },
    f => { f.args[3][3] ^= 1; },
    f => { f.bookmark.authority = new Proxy(f.states, { ownKeys: bad }); },
  ]) {
    const f = fixture();
    mutate(f);
    assert.throws(() => refreshBuildFollowup(...f.args, bad, bad, bad));
  }
  const f = fixture();
  for (const bytes of [null, undefined, '', Buffer.alloc(0), Buffer.alloc(4097)]) {
    assert.throws(() => verifyBuildFollowupRefresh(bytes, ...f.args, bad, bad, bad));
  }
  assert.equal(calls, 0);
});

test('snapshot the supplied bytes, captures and bookmark across callbacks', () => {
  for (const change of [
    f => { f.args[0][0] ^= 1; },
    f => { f.args[1][0] ^= 1; },
    f => { f.args[2][0] ^= 1; },
    f => { f.args[3][0] ^= 1; },
    f => { f.args[4].pop(); },
    f => { f.args[5].pop(); },
    f => { f.args[6].attempt = true; },
    f => { f.bookmark.authority.second.generation++; },
    (_, data) => { data[0] ^= 1; },
  ]) {
    const f = fixture();
    const data = packet(refreshBuildFollowup(...f.args, () => f.states, () => f.first, () => f.second));
    let next = 0;
    assert.throws(() => verifyBuildFollowupRefresh(data, ...f.args, () => f.states,
      () => { change(f, data); return f.first; }, () => { next++; return f.second; }));
    assert.equal(next, 0);
  }
});

test('never invoke async, generator or proxy readers or forward archive errors', () => {
  const f = fixture();
  let calls = 0;
  const bad = () => { calls++; };
  const invalid = [async () => bad(), function* () { bad(); }, new Proxy(bad, { apply: bad })];
  for (const fn of invalid) {
    assert.throws(() => refreshBuildFollowup(...f.args, fn, bad, bad));
    assert.equal(refreshBuildFollowup(...f.args, () => f.states, fn, bad).status, 'unavailable');
    assert.equal(refreshBuildFollowup(...f.args, () => f.states, () => f.first, fn).status, 'unavailable');
  }
  const failed = () => { throw new Error('secret customer directory'); };
  for (const at of [2, 3, 4]) {
    let samples = 0;
    const broken = () => ++samples === at ? { ...f.states, extra: true } : f.states;
    assert.throws(() => refreshBuildFollowup(...f.args, broken, () => f.first, () => f.second));
    assert.equal(samples, at);
  }
  assert.throws(() => refreshBuildFollowup(...f.args, failed, bad, bad),
    error => !error.message.includes('secret'));
  const getter = Object.defineProperty({ ...f.states }, 'first', { get: bad });
  assert.throws(() => refreshBuildFollowup(...f.args, () => getter, bad, bad));
  assert.equal(calls, 0);
});
