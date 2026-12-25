/** Time local checks on the same blocked inputs and callback schedules as Python. */
import assert from 'node:assert/strict';
import { hrtime } from 'node:process';
import { json } from 'node:stream/consumers';
import { invoke } from '../build_reopen/host.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';
import {
  buildActionMenu, explainBuildRefusal, verifyBuildRefusal,
} from '../../integrations/node/build-actions.mjs';

const { vectors, messages, rounds } = await json(process.stdin);
const bytes = value => Buffer.from(encode(value));
const pairs = [];
for (const { packets, views, options, live, menu, responses } of vectors) {
  const args = [...packets.map(p => Buffer.from(p)), ...views, options.expected, options.bookmark];
  const data = Buffer.from(menu);
  const { rotation } = options;
  const choices = new Map(JSON.parse(menu).options.map((action, i) => ['ABCDEF'[i], action]));
  for (const { letter, target, packet } of responses) {
    const expected = Buffer.from(packet);
    const reads = ['retry', 'stop'].includes(target) ? '' : live.reads;
    function direct(...inputs) {
      const choice = choices.get(letter);
      if (!choice) return messages.retry;
      if (choice === 'read') return messages.stop;
      const current = buildActionMenu(...inputs);
      if (!data.equals(bytes(current))) return messages.review;
      const { status, evidence, first } = current.facts;
      if (status === 'current') return messages.keep;
      if (status === 'replaced') return messages.replace;
      if (status === 'replan' && first !== null) {
        return evidence === 'uncertain' ? messages.plan : messages.first;
      }
      return messages.review;
    }

    function measure(reverse) {
      const elapsed = {};
      function timed(name, fn, ...prefix) {
        return invoke(live, reads, (...hooks) => {
          const inputs = [...prefix, ...args, ...hooks, rotation];
          const start = hrtime.bigint();
          const result = fn(...inputs);
          elapsed[name] = Number(hrtime.bigint() - start);
          return result;
        });
      }
      function local() {
        assert.equal(timed('local', direct), messages[target]);
      }
      function checked() {
        const report = timed('issue', explainBuildRefusal, data, letter);
        const start = hrtime.bigint();
        const wire = bytes(report);
        elapsed.encode = Number(hrtime.bigint() - start);
        assert.deepEqual(wire, expected);
        assert.equal(timed('verify', verifyBuildRefusal, wire, data, letter), messages[target]);
      }
      for (const method of reverse ? [checked, local] : [local, checked]) method();
      return elapsed;
    }
    pairs.push({ measure, target });
  }
}

const rows = [];
for (let turn = -1; turn < rounds; turn++) {
  for (const [index, pair] of pairs.entries()) {
    const row = pair.measure((index + turn) % 2);
    if (turn >= 0) rows.push(row);
  }
}
console.log(encode({ rows, targets: pairs.map(p => p.target), version: process.versions.node }));
