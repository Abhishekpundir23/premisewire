import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import { encodeChallenge } from './challenge.mjs';
import { clarificationReply, openClarification } from './clarify.mjs';
import { finishTrackedTurn, finishTurn } from './turns.mjs';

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

function tracked(t) {
  const context = fixture(t);
  const { db } = context;
  db.exec(`PRAGMA user_version=2;
    CREATE TABLE heads(case_id TEXT PRIMARY KEY, revision INTEGER, fingerprint TEXT);
    CREATE TABLE bindings(turn TEXT PRIMARY KEY, case_id TEXT, revision INTEGER);`);
  db.prepare('INSERT INTO heads VALUES(?,7,?)').run(question.case, question.observed);
  db.prepare('INSERT INTO bindings VALUES(?,?,7)').run(question.turn, question.case);
  const publish = (revision, pin) => db.prepare(
    'UPDATE heads SET revision=?, fingerprint=? WHERE case_id=?'
  ).run(revision, pin, question.case);
  return { ...context, publish };
}

test('workers require the corresponding store version before claiming', t => {
  const old = fixture(t);
  const current = tracked(t);
  assert.throws(() => finishTrackedTurn(old.path, host), /store v2/);
  assert.throws(() => finishTurn(current.path, host), /store v1/);
  assert.equal(old.state(), 'pending');
  assert.equal(current.state(), 'pending');
});

test('a write to another case leaves the selected case current', t => {
  const { db, path, state, publish } = tracked(t);
  const result = finishTrackedTurn(path, {
    ...host,
    latest() {
      assert.equal(state(), 'claimed');
      db.exec("INSERT INTO heads VALUES('other',88,NULL)");
      return b.fingerprint;
    },
  });
  assert.deepEqual(result, { outcome: 'answered', answer: { receipt_current: false } });
  publish(8, null);
  assert.equal(state(), 'answered');
  assert.throws(() => finishTrackedTurn(path, host), /already consumed/);
});

test('a pre-claim publication consumes the turn without inspecting the reply', t => {
  for (const pin of [a.fingerprint, b.fingerprint, null]) {
    const { path, state, publish } = tracked(t);
    publish(11, pin);
    const outcome = pin === null ? 'unavailable' : 'superseded';
    const result = finishTrackedTurn(path, {
      ...host, get wire() { assert.fail('wire inspected'); }, load: assert.fail, latest: assert.fail,
    });
    assert.deepEqual(result, { outcome, answer: null });
    assert.equal(state(), outcome);
    assert.throws(() => finishTrackedTurn(path, host), /already consumed/);
  }
});

test('the final transaction catches an update even when the old content returns', t => {
  for (const pin of [a.fingerprint, b.fingerprint, null]) {
    const { path, state, publish } = tracked(t);
    const result = finishTrackedTurn(path, {
      ...host,
      latest() {
        const snapshot = b.fingerprint;
        publish(8, a.fingerprint);
        publish(9, pin);
        return snapshot;
      },
    });
    const outcome = pin === null ? 'unavailable' : 'superseded';
    assert.deepEqual(result, { outcome, answer: null });
    assert.equal(state(), outcome);
  }
});

test('expiration, cancellation and non-answers take priority over an intervening update', t => {
  for (const outcome of ['expired', 'cancelled', 'unavailable', 'mismatch']) {
    const { db, path, state, publish } = tracked(t);
    let now = 20;
    const result = finishTrackedTurn(path, {
      ...host, clock: () => now,
      get confirmed() {
        publish(8, a.fingerprint);
        return outcome === 'mismatch' ? 'status' : host.confirmed;
      },
      latest() {
        if (outcome === 'expired') now = 30;
        if (outcome === 'cancelled') db.exec("UPDATE turns SET state='cancelled'");
        return outcome === 'unavailable' ? null : b.fingerprint;
      },
    });
    assert.deepEqual(result, { outcome, answer: null });
    assert.equal(state(), outcome);
  }
});

test('missing, inconsistent or malformed revision metadata blocks the claim', t => {
  for (const sql of [
    'DELETE FROM heads', 'DELETE FROM bindings', 'UPDATE heads SET revision=6',
    "UPDATE bindings SET case_id='other'; UPDATE heads SET case_id='other'",
    'UPDATE heads SET fingerprint=NULL', 'UPDATE heads SET revision=7.5',
    'UPDATE bindings SET revision=0', 'UPDATE heads SET revision=9007199254740992',
    "UPDATE heads SET revision=8, fingerprint='oops'",
  ]) {
    const { db, path, state } = tracked(t);
    db.exec(sql);
    assert.throws(() => finishTrackedTurn(path, {
      ...host, get wire() { assert.fail('wire inspected'); },
    }), /binding|range|represented/i);
    assert.equal(state(), 'pending');
  }
});

test('retargeting a binding mid-read cannot make a newer publication look current', t => {
  const { db, path, state, publish } = tracked(t);
  assert.throws(() => finishTrackedTurn(path, {
    ...host,
    latest() {
      publish(8, b.fingerprint);
      db.exec('UPDATE bindings SET revision=8');
      return b.fingerprint;
    },
  }), /binding/);
  assert.equal(state(), 'failed');
});
