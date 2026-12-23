/** The control pipe is outside the timed interval. No journal paths are supplied. */
import assert from 'node:assert/strict';
import { createInterface } from 'node:readline';
import { buildWorkerChannel, refreshBuildFromWorker } from '../../integrations/node/build-worker.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
let inputs, states, exchange;
for await (const line of lines) {
  if (!inputs) {
    const config = JSON.parse(line);
    const { previous, explanation, left, right, expected, bookmark } = config.inputs;
    inputs = [Buffer.from(encode(previous)), Buffer.from(encode(explanation)),
      left, right, expected, bookmark];
    states = config.states;
    exchange = buildWorkerChannel(config.channel, 5000);
    continue;
  }
  const state = states[Number(line)];
  let reads = 0;
  const authority = () => { reads++; return state; };
  const start = process.hrtime.bigint();
  const packet = await refreshBuildFromWorker(...inputs, authority, exchange);
  const elapsed = Number(process.hrtime.bigint() - start);
  assert.equal(reads, 2);
  process.stdout.write(encode({ elapsed, packet }) + '\n');
}
