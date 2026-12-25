/** Independently issue and verify the same blocked-review messages in Node. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { invoke } from '../build_reopen/host.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import {
  buildActionMenu, explainBuildRefusal, verifyBuildRefusal,
} from '../../integrations/node/build-actions.mjs';

const bytes = value => Buffer.from(encode(value));
const vectors = JSON.parse(readFileSync(0, 'utf8'));
const digest = createHash('sha256');
const totals = { cases: vectors.length };
function add(key, value = 1) {
  totals[key] = (totals[key] ?? 0) + value;
}

for (const { case: c, shown, live, revoked, renewed, rotation, menu, responses } of vectors) {
  const args = [bytes(c.old.answer), bytes(c.old.plan), bytes(c.old.first),
    bytes(c.report), ...c.series, c.host, c.bookmark];
  const initial = invoke(shown, shown.reads, (...hooks) => buildActionMenu(...args, ...hooks, rotation));
  assert.equal(encode(initial), menu);
  const data = Buffer.from(menu);
  const withdrawn = live.name.startsWith('withdraw-');
  for (const { letter, packet, text, other } of responses) {
    const choice = initial.options['ABCDEF'.indexOf(letter)];
    const fixed = choice === 'read' || !choice;
    const call = (trial, fn) => invoke(trial, fixed ? '' : trial.reads,
      (...hooks) => fn(...args, ...hooks, rotation));
    if (packet === undefined) {
      call(live, (...inputs) => assert.throws(() => explainBuildRefusal(data, letter, ...inputs),
        error => error.constructor === Error));
      add('supported');
      continue;
    }
    const report = call(live, (...inputs) => explainBuildRefusal(data, letter, ...inputs));
    assert.equal(encode(report), packet);
    const received = Buffer.from(packet);
    const guidance = call(live, (...inputs) => verifyBuildRefusal(received, data, letter, ...inputs));
    assert.equal(guidance, text);
    digest.update(received).update('\n').update(guidance).update('\n');
    add('refusals');
    add('packet_bytes', received.length);
    add('text_bytes', Buffer.byteLength(guidance));
    add('static', Number(fixed));
    add('withdrawn_reviews', Number(withdrawn && report.next === 'review'));
    if (report.binding) {
      function reject(trial, submitted) {
        call(trial, (...inputs) => assert.throws(
          () => verifyBuildRefusal(received, data, submitted, ...inputs),
          error => error.constructor === Error));
      }
      reject(live, other);
      reject(renewed, letter);
      reject(revoked, letter);
      add('swapped_rejected');
      add('renewed_rejected');
      add('withdrawn_rejected');
    }
  }
}
console.log(encode({ ...totals, digest: digest.digest('hex') }));
