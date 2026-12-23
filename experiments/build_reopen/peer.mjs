/** Check saved decisions and fresh approval windows against the same independent fixtures. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { pinBuild } from '../../integrations/node/build-review.mjs';
import { explainBuild } from '../../integrations/node/build-explanation.mjs';
import {
  bookmarkBuildFollowup, refreshBuildFollowup, verifyBuildFollowupRefresh,
} from '../../integrations/node/build-reopen.mjs';

const cases = JSON.parse(readFileSync(0, 'utf8'));
const bytes = obj => Buffer.from(encode(obj));
const stamp = obj => createHash('sha256').update(bytes(obj)).digest('hex');
const initial = stamp(cases);
const stream = createHash('sha256');
let verified = 0, rejected = 0, openings = 0, size = 0;

function check(t, reads, call) {
  const state = structuredClone(t.opening);
  let log = '';
  function authority() {
    log += 'A';
    return state;
  }
  function lookup(key, phase, permission) {
    log += phase === 2 ? '2' : '1';
    if (t.at === phase) Object.assign(state, structuredClone(t.closing));
    if (t.fault === 'offline-' + phase || t.fault === 'target-' + phase ||
        permission.target !== t.targets[key]) throw new Error('Archive unavailable');
    const row = structuredClone(t.rows[key]);
    if (t.fault === 'row-' + phase) row.revision++;
    return row;
  }
  const value = call(authority, access => lookup('first', log.includes('1') ? 3 : 1, access),
    access => lookup('second', 2, access));
  assert.equal(log, reads, t.name);
  return value;
}

for (const { modes, series, host, report, old, bookmark, trials } of cases) {
  const local = pinBuild(...series, modes);
  assert.equal(encode(local), encode(host));
  const explanation = bytes(explainBuild(...series, local));
  assert.deepEqual(explanation, bytes(report));
  const args = [bytes(old.answer), bytes(old.plan), bytes(old.first), explanation, ...series, local];
  const saved = check(trials[0], 'A1A2A1A', (...hooks) => bookmarkBuildFollowup(...args, ...hooks));
  assert.equal(encode(saved), encode(bookmark));
  args.push(saved);
  openings++;
  let original;
  for (const t of trials) {
    const samples = [...t.reads].filter(c => c === 'A').map(() => stamp(t.opening));
    samples[samples.length - 1] = stamp(t.closing);
    const expected = bytes({
      format: 'premisewire/build-followup-refresh/1', bookmark: stamp(saved), samples,
      status: t.status, first: t.first, current: t.current,
    });
    const result = check(t, t.reads, (...hooks) => refreshBuildFollowup(...args, ...hooks));
    const packet = bytes(result);
    assert.deepEqual(packet, expected, t.name);
    const checked = check(t, t.reads, (...hooks) => verifyBuildFollowupRefresh(packet, ...args, ...hooks));
    assert.deepEqual(bytes(checked), packet);
    verified++;
    size += packet.length;
    stream.update(packet).update('\n');
    if (t.name === 'same') original = packet;
    const status = result.status === 'current' ? 'withdrawn' : 'current';
    check(t, t.reads, (...hooks) => {
      assert.throws(() => verifyBuildFollowupRefresh(bytes({ ...result, status }), ...args, ...hooks));
      rejected++;
    });
  }
  check(trials.find(t => t.name === 'withdraw-first'), 'A', (...hooks) => {
    assert.throws(() => verifyBuildFollowupRefresh(original, ...args, ...hooks));
    rejected++;
  });
  check(trials[0], '', (...hooks) => {
    const invalid = Buffer.concat([args[0], Buffer.from('\n')]);
    assert.throws(() => refreshBuildFollowup(invalid, ...args.slice(1), ...hooks));
    rejected++;
  });
}
assert.equal(stamp(cases), initial);
console.log(encode({ verified, rejected, openings, packet_bytes: size, packet_digest: stream.digest('hex') }));
