/** Replay every letter under fresh archive permissions for each rotated menu. */
import assert from 'node:assert/strict';
import { invoke } from '../build_reopen/host.mjs';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import {
  buildActionMenu, checkBuildAction, recommendBuildAction, verifyBuildActionMenu,
} from '../../integrations/node/build-actions.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

const fixtures = JSON.parse(readFileSync(0, 'utf8'));
const bytes = obj => Buffer.from(encode(obj));
const stamp = obj => createHash('sha256').update(bytes(obj)).digest('hex');
const initial = stamp(fixtures);
const menus = createHash('sha256'), decisions = createHash('sha256');
const totals = {
  cases: fixtures.length, verified: 0, recommended: 0, proposals: 0, accepted: 0, rejected: 0,
  read_rejected: 0, null_rejected: 0, stale_rejected: 0, menu_bytes: 0, decision_bytes: 0,
};
const actions = ['keep', 'replace', 'first', 'plan', 'hold', 'read'];
const letters = 'ABCDEF';

for (const { name, case: saved, trial, gold } of fixtures) {
  const { old, report, series, host, bookmark } = saved;
  const args = [bytes(old.answer), bytes(old.plan), bytes(old.first), bytes(report),
    ...series, host, bookmark];
  const renewed = structuredClone(trial);
  renewed.opening.first.generation++;
  renewed.closing.first.generation++;
  for (let rotation = 0; rotation < actions.length; rotation++) {
    const options = actions.slice(rotation).concat(actions.slice(0, rotation));
    const run = (t, fn, ...prefix) => invoke(t, t.reads,
      (...hooks) => fn(...prefix, ...args, ...hooks, rotation));
    const reject = (t, reads, fn, ...prefix) => invoke(t, reads, (...hooks) =>
      assert.throws(() => fn(...prefix, ...args, ...hooks, rotation),
        error => error.constructor === Error, name));
    const menu = run(trial, buildActionMenu);
    assert.deepEqual(menu.options, options);
    const packet = bytes(menu);
    assert.deepEqual(bytes(run(trial, verifyBuildActionMenu, packet)), packet);
    totals.verified++;
    const decision = bytes(run(trial, recommendBuildAction, packet));
    assert.deepEqual(decision, bytes({ format: 'premisewire/build-action/1',
      menu: stamp(menu), action: gold }), name);
    totals.recommended++;
    menus.update(packet).update('\n');
    decisions.update(decision).update('\n');
    totals.menu_bytes += packet.length;
    totals.decision_bytes += decision.length;

    for (const [i, action] of options.entries()) {
      totals.proposals++;
      if (action === gold) {
        assert.deepEqual(bytes(run(trial, checkBuildAction, packet, letters[i])), decision);
        totals.accepted++;
      } else {
        reject(trial, action === 'read' ? '' : trial.reads, checkBuildAction, packet, letters[i]);
        totals.rejected++;
        if (action === 'read') totals.read_rejected++;
      }
    }
    reject(trial, '', checkBuildAction, packet, null);
    totals.null_rejected++;

    // A generation change preserves every visible fact and the safe action.
    // Even the previously correct letter must fail with the retired menu.
    const fresh = run(renewed, buildActionMenu);
    assert.notEqual(fresh.refresh, menu.refresh);
    assert.deepEqual(fresh.facts, menu.facts);
    reject(renewed, renewed.reads, checkBuildAction, packet, letters[options.indexOf(gold)]);
    totals.stale_rejected++;
  }
}
assert.equal(stamp(fixtures), initial);
console.log(encode({ ...totals, menu_digest: menus.digest('hex'), decision_digest: decisions.digest('hex') }));
