/** The reader receives its own trusted inputs and an address, never a SQLite path. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  buildWorkerChannel, refreshBuildFromWorker, verifyBuildFromWorker,
} from '../../integrations/node/build-worker.mjs';
import { encodeChallenge as encode } from '../../integrations/node/challenge.mjs';

const { channel, inputs, trials } = JSON.parse(readFileSync(0, 'utf8'));
const { previous, explanation, left, right, expected, bookmark } = inputs;
const send = buildWorkerChannel(channel);
const bytes = value => Buffer.from(encode(value));
const observations = [];

for (const verify of [false, true]) {
  for (const [i, { opening, closing }] of trials.entries()) {
    const costs = { reader_reads: 0, requests: 0, request_bytes: 0, reply_bytes: 0 };
    const authority = () => ++costs.reader_reads === 1 ? opening : closing;
    const exchange = async query => {
      costs.requests++;
      costs.request_bytes += query.length;
      const response = await send(query);
      costs.reply_bytes += response.length;
      return response;
    };
    const args = [bytes(previous), bytes(explanation), left, right, expected, bookmark,
      authority, exchange];
    const packet = verify
      ? await verifyBuildFromWorker(bytes(observations[i].packet), ...args)
      : await refreshBuildFromWorker(...args);
    assert.equal(costs.reader_reads, 2);
    assert.equal(costs.requests, opening.grant && opening.context === explanation.context ? 1 : 0);
    if (verify) assert.deepEqual({ packet, costs }, observations[i]);
    else observations.push({ packet, costs });
  }
}
process.stdout.write(encode(observations));
