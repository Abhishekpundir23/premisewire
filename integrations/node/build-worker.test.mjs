import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { chmodSync, mkdtempSync, rmSync, symlinkSync, unlinkSync } from 'node:fs';
import { createServer } from 'node:net';
import { test } from 'node:test';
import { setImmediate as later } from 'node:timers/promises';
import { answerBuild } from './build-answer.mjs';
import { explainBuild } from './build-explanation.mjs';
import { bookmarkBuildAnswer, refreshBuildAnswer } from './build-refresh.mjs';
import { pinBuild } from './build-review.mjs';
import { buildWorkerChannel, refreshBuildFromWorker, verifyBuildFromWorker } from './build-worker.mjs';
import { _captureFromRows, encodeChallenge as encode } from './challenge.mjs';

const packet = value => Buffer.from(encode(value));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const hash = value => digest(packet(value));
const unix = { skip: process.platform === 'win32' };
const unavailable = /^Error: Build worker unavailable$/;

function fixture() {
  const left = [0, 1, 2].map(n => _captureFromRows({
    format: 'premisewire/github-checks/1', repository: 'example/checkout',
    workflow_id: 7, run_id: 42, sha: 'a'.repeat(40), jobs: { Unit: null, Build: null },
  }, { attempt: 1, status: n === 2 ? 'completed' : 'in_progress', conclusion: n === 2 ? 'success' : null },
    [101, 102].map((id, i) => i + n >= 2 ? [id, 'completed', 'success'] : [id, 'queued', null])));
  const right = [left[0], left[2]], host = pinBuild(left, right, { left_mode: 'commits' });
  const report = explainBuild(left, right, host);
  function revision(revision, first) {
    const scope = { archive: 'example-log', revision, explanation: hash(report) };
    const row = { format: 'premisewire/build-publications/1', ...scope, question: report.question, first };
    const grant = { format: 'premisewire/build-lookup/1', ...scope, record: hash(row) };
    const permission = { format: 'premisewire/build-archive/1', ...scope, target: 'b'.repeat(64) };
    return { row, authority: { format: 'premisewire/build-authority/1', context: report.context,
      generation: revision, permission, grant } };
  }
  const { row, authority } = revision(1, [1, 2]);
  const inputs = [packet(report), left, right, host];
  const previous = packet(answerBuild(...inputs, authority.grant, () => row));
  const saved = bookmarkBuildAnswer(previous, ...inputs, authority.grant, () => row);
  return { args: [previous, ...inputs, saved], row, authority, revision };
}

function reply(query, first = [1, 2]) {
  return packet({ format: 'premisewire/build-read-result/1', request: digest(query), first });
}

test('worker and direct readers agree byte for byte, with one new challenge per check', async () => {
  const { args, revision } = fixture();
  const requests = [];
  for (const [n, first] of [[1, [1, 2]], [2, [1, 1]], [3, [2, 1]], [4, [null, 2]]]) {
    const { row, authority } = revision(n, first);
    const expected = refreshBuildAnswer(...args, () => authority, () => row);
    let samples = 0;
    const active = () => { samples++; return authority; };
    const exchange = async bytes => {
      requests.push({ bytes, authority: hash(authority), samples });
      return new Uint8Array(reply(bytes, first));
    };
    const result = await refreshBuildFromWorker(...args, active, exchange);
    assert.deepEqual(packet(result), packet(expected));
    assert.deepEqual(await verifyBuildFromWorker(packet(result), ...args, active, exchange), expected);
    assert.equal(samples, 4);
  }
  assert.deepEqual(requests.map(r => r.samples), [1, 3, 1, 3, 1, 3, 1, 3]);
  for (const { bytes, authority } of requests) {
    const { nonce } = JSON.parse(bytes);
    assert.match(nonce, /^[a-f0-9]{64}$/);
    assert.deepEqual(bytes, packet({ format: 'premisewire/build-read/1', authority, nonce }));
  }
  assert.equal(new Set(requests.map(r => JSON.parse(r.bytes).nonce)).size, requests.length);
});

test('invalid, withdrawn and recaptured inputs do not contact the worker', async () => {
  const { args, authority } = fixture();
  let requests = 0;
  const exchange = () => { requests++; };
  for (const [status, change] of [
    ['withdrawn', { permission: null, grant: null }], ['recaptured', { context: 'e'.repeat(64) }],
  ]) {
    let samples = 0;
    const result = await refreshBuildFromWorker(...args, () => {
      samples++;
      return { ...authority, ...change };
    }, exchange);
    assert.equal(result.status, status);
    assert.equal(result.current, null);
    assert.equal(samples, 2);
  }
  await assert.rejects(refreshBuildFromWorker(...args, () => ({ ...authority, generation: 0 }), exchange));
  await assert.rejects(verifyBuildFromWorker(Buffer.alloc(4097), ...args, () => authority, exchange));
  args[0].fill(0);
  await assert.rejects(refreshBuildFromWorker(...args, () => authority, exchange));
  assert.equal(requests, 0);
});

test('authorization changes win even over a failed exchange', async () => {
  for (const fail of [true, false]) {
    const { args, authority } = fixture();
    const opening = hash(authority);
    let reads = 0;
    const pending = refreshBuildFromWorker(...args, () => { reads++; return authority; }, async q => {
      await later();
      if (fail) throw new Error('private path');
      return reply(q);
    });
    assert.equal(reads, 1);
    authority.generation++;
    assert.deepEqual(await pending, {
      format: 'premisewire/build-refresh/1', bookmark: hash(args[5]), opening, closing: hash(authority),
      status: 'changed', current: null,
    });
    assert.equal(reads, 2);
  }
  const { args, authority } = fixture();
  const sequence = [authority, { ...authority, generation: 0 }];
  await assert.rejects(refreshBuildFromWorker(...args, () => sequence.shift(), async q => reply(q)));
  assert.equal(sequence.length, 0);
});

test('a saved worker reply cannot answer a fresh challenge even for the same record', async () => {
  const { args, authority } = fixture();
  let old;
  const active = () => authority;
  const result = await refreshBuildFromWorker(...args, active, async q => (old = reply(q)));
  const stale = await refreshBuildFromWorker(...args, active, async () => old);
  assert.equal(stale.status, 'unavailable');
  assert.equal(stale.current, null);
  await assert.rejects(verifyBuildFromWorker(packet(result), ...args, active, async () => old));
  const changed = packet(result);
  await assert.rejects(verifyBuildFromWorker(changed, ...args, active, async q => {
    changed.fill(0);
    return reply(q);
  }));
});

test('wrong rows, altered nonces and malformed frames always withhold and recheck', async () => {
  const { args, authority } = fixture();
  for (const exchange of [
    null, () => undefined, q => reply(q).toString(), () => Buffer.alloc(0), () => Buffer.alloc(513),
    () => Buffer.from([255]), q => Buffer.concat([reply(q), Buffer.from('\n')]),
    q => reply(q, [1, 1]), q => reply(q, [1, 2, 3]), q => reply(q, [1, false]),
    q => reply(q, [null, null]), q => reply(q, [0, 1]), q => reply(q, [1, 2 ** 53]),
    q => packet({ ...JSON.parse(reply(q)), path: '/private' }),
    q => Buffer.from(reply(q).toString().replace('"first":', '"first":[1,2],"first":')),
    q => { q.fill(0); return reply(q); }, () => Promise.reject(new Error('private')),
  ]) {
    let reads = 0;
    const result = await refreshBuildFromWorker(...args, () => { reads++; return authority; }, exchange);
    assert.equal(result.status, 'unavailable');
    assert.equal(result.current, null);
    assert.equal(reads, 2);
  }
});

test('inputs must survive the await even when the exchange fails', async () => {
  for (const change of [
    ([previous]) => previous.fill(0), ([, explanation]) => explanation.fill(0),
    ([, , left]) => left.reverse(), ([, , , right]) => right.push(right.at(-1)),
    ([, , , , host]) => host.attempt++, ([, , , , , saved]) => saved.revision++,
  ]) {
    for (const fail of [true, false]) {
      const { args, authority } = fixture();
      const pending = refreshBuildFromWorker(...args, () => authority, async q => {
        await later();
        return fail ? null : reply(q);
      });
      change(args);
      await assert.rejects(pending);
    }
  }
});

async function worker(t, respond) {
  const dir = mkdtempSync('/tmp/pw-'), path = dir + '/sock';
  const sockets = new Set(), requests = [];
  const server = createServer({ allowHalfOpen: true }, socket => {
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
    socket.on('error', () => socket.destroy());
    const chunks = [];
    socket.on('data', part => chunks.push(part));
    socket.on('end', () => {
      const request = Buffer.concat(chunks);
      requests.push(request);
      respond(socket, request);
    });
  });
  t.after(async () => {
    for (const socket of sockets) socket.destroy();
    if (server.listening) await new Promise(resolve => server.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  });
  server.listen(path);
  await once(server, 'listening');
  return { dir, path, requests };
}

test('a split reply remains valid after the worker unlinks its final socket', unix, async t => {
  const { args, authority, row } = fixture();
  const { path, requests } = await worker(t, (socket, query) => {
    const result = reply(query);
    unlinkSync(path);
    socket.write(result.subarray(0, 12));
    setImmediate(() => socket.end(result.subarray(12)));
  });
  const active = () => authority;
  const send = buildWorkerChannel(path);
  const result = await refreshBuildFromWorker(...args, active, send);
  assert.deepEqual(result, refreshBuildAnswer(...args, active, () => row));
  const offline = await refreshBuildFromWorker(...args, active, send);
  assert.equal(offline.status, 'unavailable');
  assert.equal(offline.current, null);
  assert.equal(requests.length, 1);
  await assert.rejects(send(requests[0]), unavailable);
});

test('a partial message, disconnect or excess response is never a live answer', unix, async t => {
  const responses = [
    s => s.end(), (s, q) => s.end(reply(q).subarray(0, 30)), s => s.end(Buffer.alloc(513)),
    (s, q) => { s.write(reply(q)); s.end('extra'); },
  ];
  const { path, requests } = await worker(t, (s, q) => responses.shift()(s, q));
  const { args, authority } = fixture();
  const send = buildWorkerChannel(path);
  for (let i = 0; i < 4; i++) {
    const result = await refreshBuildFromWorker(...args, () => authority, send);
    assert.equal(result.status, 'unavailable');
    assert.equal(result.current, null);
  }
  assert.equal(requests.length, 4);
});

test('the channel waits for EOF under a deadline even after a complete response', unix, async t => {
  const { path } = await worker(t, (socket, request) => socket.write(reply(request)));
  const send = buildWorkerChannel(path, 100);
  const { args, authority } = fixture();
  const result = await refreshBuildFromWorker(...args, () => authority, send);
  assert.equal(result.status, 'unavailable');
  assert.equal(result.current, null);
});

test('local channel guards protect the path and outbound frame before each connection', unix, async t => {
  for (const path of [null, 'tmp/relative', '/private/\0name', '/a/../b', '/' + 'é'.repeat(52),
    '/tmp/\ud800']) assert.throws(() => buildWorkerChannel(path));
  for (const timeout of [0, -1, 1.5, '2', 30001, Infinity]) {
    assert.throws(() => buildWorkerChannel('/tmp/private/missing', timeout));
  }
  const { dir, path, requests } = await worker(t, (s, q) => s.end(reply(q)));
  const send = buildWorkerChannel(path);
  const valid = { format: 'premisewire/build-read/1', authority: '7'.repeat(64), nonce: 'a'.repeat(64) };
  const bytes = packet(valid);
  for (const bad of [packet({ ...valid, path }), packet({ ...valid, nonce: 'abc' }),
    packet({ ...valid, authority: null }), Buffer.alloc(513), Buffer.from('{"nonce":1}')]) {
    await assert.rejects(send(bad), unavailable);
  }
  assert.deepEqual(await send(bytes), reply(bytes));
  symlinkSync(dir, dir + '/alias');
  symlinkSync(path, dir + '/other');
  await assert.rejects(buildWorkerChannel(dir + '/alias/sock')(bytes), unavailable);
  await assert.rejects(buildWorkerChannel(dir + '/other')(bytes), unavailable);
  chmodSync(dir, 0o750);
  await assert.rejects(send(bytes), unavailable);
  assert.equal(requests.length, 1);
});
