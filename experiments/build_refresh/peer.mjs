/** Check the same authority transitions and original bytes in the Node.js reader. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import { pinBuild } from '../../integrations/node/build-review.mjs';
import { explainBuild } from '../../integrations/node/build-explanation.mjs';
import {
  bookmarkBuildAnswer, refreshBuildAnswer, verifyBuildRefresh,
} from '../../integrations/node/build-refresh.mjs';

const cases = JSON.parse(readFileSync(0, 'utf8'));
const bytes = x => Buffer.from(encode(x));
const stamp = x => createHash('sha256').update(bytes(x)).digest('hex');
const initial = stamp(cases);
const digest = createHash('sha256');
let verified = 0, rejected = 0, openings = 0, size = 0;

function check(trial, reads, call, authorityReads = 2) {
  const state = structuredClone(trial.opening);
  let polls = 0, lookups = 0;
  const close = () => Object.assign(state, structuredClone(trial.closing));
  const result = call(() => {
    if (++polls > 1) close();
    return state;
  }, permission => {
    lookups++;
    close();
    if (permission.target !== trial.target) throw new Error('Missing or different journal');
    return structuredClone(trial.row);
  });
  assert.equal(polls, authorityReads);
  assert.equal(lookups, reads);
  return result;
}

for (const { modes, series, host, report, openings: items } of cases) {
  const local = pinBuild(...series, modes);
  assert.equal(encode(local), encode(host));
  const explanation = bytes(explainBuild(...series, local));
  assert.deepEqual(explanation, bytes(report));
  for (const { old, bookmark, trials } of items) {
    const args = [bytes(old.answer), explanation, ...series, local];
    const saved = bookmarkBuildAnswer(...args, old.authority.grant, () => old.row);
    assert.equal(encode(saved), encode(bookmark));
    openings++;
    args.push(saved);
    let before;
    for (const t of trials) {
      const reads = ['withdrawn', 'recaptured'].includes(t.status) ? 0 : 1;
      const expected = bytes({
        format: 'premisewire/build-refresh/1', bookmark: stamp(saved),
        opening: stamp(t.opening), closing: stamp(t.closing), status: t.status, current: t.current,
      });
      const result = check(t, reads, (...hooks) => refreshBuildAnswer(...args, ...hooks));
      const packet = bytes(result);
      assert.deepEqual(packet, expected, t.name);
      const reply = check(t, reads, (...hooks) => verifyBuildRefresh(packet, ...args, ...hooks));
      assert.deepEqual(bytes(reply), packet);
      digest.update(packet).update('\n');
      size += packet.length;
      verified++;
      if (t.name === 'same') before = packet;
      const status = t.status === 'current' ? 'withdrawn' : 'current';
      const forged = bytes({ ...result, status });
      check(t, reads, (...hooks) => {
        assert.throws(() => verifyBuildRefresh(forged, ...args, ...hooks));
        rejected++;
      });
    }
    check(trials.find(t => t.name === 'withdrawn'), 0, (...hooks) => {
      assert.throws(() => verifyBuildRefresh(before, ...args, ...hooks));
      rejected++;
    });
    check(trials[0], 0, (...hooks) => {
      const bad = Buffer.concat([args[0], Buffer.from('\n')]);
      assert.throws(() => refreshBuildAnswer(bad, ...args.slice(1), ...hooks));
      rejected++;
    }, 0);
  }
}
assert.equal(stamp(cases), initial);
console.log(encode({ verified, rejected, openings, packet_bytes: size, packet_digest: digest.digest('hex') }));
