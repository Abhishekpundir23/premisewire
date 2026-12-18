/** One local Node recipient. The test driver supplies a private configuration at startup.
 * Operation names and results are harness frames. Only the embedded wire messages
 * are passed between the producer and the recipient APIs.
 */
import { readFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { hash } from '../../integrations/node/review-wire.mjs';
import {
  acceptReview, readReview, reviewReceipt, withdrawReview,
} from '../../integrations/node/review-receiver.mjs';

setTimeout(() => process.exit(1), 30_000).unref();
const { host, request, slots } = JSON.parse(readFileSync('host.json', 'utf8'));
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity })[Symbol.asyncIterator]();
const send = (kind, data) => console.log(JSON.stringify([kind, data]));
const denied = 'Review unavailable. Ask the host to refresh the review.';

function withdraw(op, wire) {
  const route = op === 'wrong_task' ? { ...host, task: 'other' } : host;
  send('result', withdrawReview(request, wire, route));
}

async function confirm(probe) {
  send('probe', probe);
  // Permit a correction on the control channel before the reply reaches the API.
  while (true) {
    const [op, wire] = JSON.parse((await lines.next()).value);
    if (op === 'reply') {
      if (wire === null) throw new Error('No confirmation');
      return wire;
    }
    if (op !== 'withdraw' && op !== 'wrong_task') throw new Error('Unexpected callback frame');
    withdraw(op, wire);
  }
}

for await (const line of lines) {
  const [op, wire, encoding] = JSON.parse(line);
  if (op === 'withdraw' || op === 'wrong_task') {
    withdraw(op, wire);
    continue;
  }
  try {
    if (op === 'accept') {
      send('result', await acceptReview(request, wire, slots, host, confirm, encoding));
    } else if (op === 'read') {
      // The offline scorer receives a digest only. Fields stay local.
      send('result', hash(await readReview(request, slots, host, confirm)));
    } else if (op === 'receipt') {
      send('result', reviewReceipt(request, host));
    } else {
      throw new Error('Unexpected operation');
    }
  } catch (error) {
    if (error.message !== denied) throw error;
    send('held', null);
  }
}
