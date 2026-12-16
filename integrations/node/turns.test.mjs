import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { clarificationReply, openClarification } from './clarify.mjs';
import { finishTurn } from './turns.mjs';

const capture = name => JSON.parse(readFileSync(
  new URL('../../examples/rerun/' + name + '.json', import.meta.url), 'utf8'));
const a = capture('before');
const b = capture('after');
const { question } = openClarification({
  caseId: 'parcel', baseline: a.fingerprint, observed: b.fingerprint,
  anchor: 'status', mode: 'focused', turn: 'round-2',
});
const host = {
  session: 'desk', turn: question.turn, clock: () => 20,
  wire: encodeChallenge(clarificationReply(question, 'switch')),
  confirmed: 'receipt', load: () => [a, b], latest: () => b.fingerprint,
};

// Keep a second connection open as the authority. Changes made there must
// commit before a worker can consult evidence or return an answer.
function fixture(t, permission = 'both') {
  const dir = mkdtempSync(join(tmpdir(), 'premisewire-turns-'));
  const path = join(dir, 'review %#.db');
  const db = new DatabaseSync(path);
  t.after(() => {
    db.close();
    rmSync(dir, { recursive: true, force: true });
  });
  db.exec('PRAGMA application_id=0x50575431; PRAGMA user_version=1;' +
    'CREATE TABLE turns(turn TEXT PRIMARY KEY, session TEXT, question TEXT, ' +
    'expires_at INTEGER, permission TEXT, state TEXT, successor TEXT)');
  db.prepare("INSERT INTO turns VALUES(?,?,?,30,?,'pending',NULL)")
    .run(host.turn, host.session, encodeChallenge(question), permission);
  const state = () => db.prepare('SELECT state FROM turns').get().state;
  return { db, path, state };
}

test('claim is visible before reading the reply and rejects re-entry and lost-ack retries', t => {
  const { db, path, state } = fixture(t);
  let reads = 0;
  const attempt = {
    ...host,
    get wire() {
      assert.equal(state(), 'claimed');
      assert.throws(() => finishTurn(path, host), /already consumed/);
      return Buffer.from(host.wire);
    },
    load() { reads++; return host.load(); },
  };
  assert.deepEqual(finishTurn(path, attempt), {
    outcome: 'answered', answer: { receipt_current: false },
  });
  assert.equal(state(), 'answered');
  assert.throws(() => finishTurn(path, attempt), /already consumed/);
  assert.equal(reads, 1);
  assert.equal(db.prepare('SELECT question FROM turns').get().question, encodeChallenge(question));
});

test('unknown sessions and malformed clocks leave a pending turn for its owner', t => {
  const { path, state } = fixture(t);
  for (const changes of [{ session: 'other' }, { turn: 'missing' }, { session: 'BAD' },
    { turn: 'x'.repeat(49) }, { clock: () => -1 }, { clock: () => 1.5 },
    { clock: () => 2 ** 53 }, { clock: () => '20' }, { clock: async () => 1 }]) {
    assert.throws(() => finishTurn(path, { ...host, ...changes }));
    assert.equal(state(), 'pending');
  }
  assert.equal(finishTurn(path, host).outcome, 'answered');
});

test('store permission cannot be expanded by the worker', t => {
  const { path, state } = fixture(t, 'status');
  assert.deepEqual(finishTurn(path, { ...host, grant: 'both', load: assert.fail }),
    { outcome: 'denied', answer: null });
  assert.equal(state(), 'denied');
});

test('expiry is inclusive and prevents inspecting the wire or returning a late answer', t => {
  const early = fixture(t);
  assert.deepEqual(finishTurn(early.path, {
    ...host, clock: () => 30, get wire() { assert.fail('wire inspected'); },
  }), { outcome: 'expired', answer: null });
  assert.equal(early.state(), 'expired');
  assert.throws(() => finishTurn(early.path, host), /already consumed/);
  const late = fixture(t);
  let now = 29;
  assert.deepEqual(finishTurn(late.path, {
    ...host, clock: () => now, latest() { now++; return b.fingerprint; },
  }), { outcome: 'expired', answer: null });
  assert.equal(late.state(), 'expired');
});

test('authority can end an in-flight claim and withhold the answer', t => {
  for (const outcome of ['cancelled', 'revoked', 'replaced', 'expired', 'unsupported', 'skipped']) {
    const { db, path, state } = fixture(t);
    const result = finishTurn(path, {
      ...host,
      latest() {
        db.prepare('UPDATE turns SET state=?').run(outcome);
        return b.fingerprint;
      },
    });
    assert.deepEqual(result, { outcome, answer: null });
    assert.equal(state(), outcome);
    assert.throws(() => finishTurn(path, host), /already consumed/);
  }
});

test('a stale observation and an independent mismatch persist without any answer', t => {
  const { path, state } = fixture(t);
  assert.deepEqual(finishTurn(path, { ...host, latest: () => a.fingerprint }),
    { outcome: 'superseded', answer: null });
  assert.equal(state(), 'superseded');
  const other = fixture(t);
  assert.deepEqual(finishTurn(other.path, {
    ...host, confirmed: 'status', get load() { assert.fail('reader inspected'); },
  }), { outcome: 'mismatch', answer: null });
  assert.equal(other.state(), 'mismatch');
});

test('a failed reader or invalid wire consumes the turn and preserves the original error', t => {
  const failure = new Error('read stopped');
  for (const changes of [{ load() { throw failure; } }, { wire: host.wire + ' ' }]) {
    const { path, state } = fixture(t);
    assert.throws(() => finishTurn(path, { ...host, ...changes }),
      changes.load ? failure : /canonical reply/);
    assert.equal(state(), 'failed');
    assert.throws(() => finishTurn(path, host), /already consumed/);
  }
  const { db, path, state } = fixture(t);
  assert.throws(() => finishTurn(path, {
    ...host, load() { db.exec("UPDATE turns SET state='cancelled'"); throw failure; },
  }), failure);
  assert.equal(state(), 'cancelled');
});

test('a mismatched question or mutation of an active claim cannot publish an answer', t => {
  const bad = fixture(t);
  bad.db.prepare('UPDATE turns SET question=?')
    .run(encodeChallenge({ ...question, turn: 'round-3' }));
  assert.throws(() => finishTurn(bad.path, { ...host, load: assert.fail }), /Stored question/);
  assert.equal(bad.state(), 'failed');
  const { db, path, state } = fixture(t);
  assert.throws(() => finishTurn(path, {
    ...host, load() { db.exec("UPDATE turns SET permission='none'"); return [a, b]; },
  }), /claim changed/);
  assert.equal(state(), 'failed');
});

test('worker cannot initialize missing or unrelated stores', t => {
  const { db, path, state } = fixture(t);
  assert.throws(() => finishTurn(path + '.absent', host));
  assert.ok(!existsSync(path + '.absent'));
  assert.throws(() => finishTurn(':memory:', host));
  db.exec('PRAGMA user_version=2');
  assert.throws(() => finishTurn(path, host), /turn store/);
  db.exec('PRAGMA user_version=1; PRAGMA application_id=0');
  assert.throws(() => finishTurn(path, host), /turn store/);
  assert.equal(state(), 'pending');
});
