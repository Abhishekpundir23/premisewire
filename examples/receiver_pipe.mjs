/** One disposable Node worker. The Python harness supplies a private working directory. */
import { readFileSync } from 'node:fs';
import { isDeepStrictEqual } from 'node:util';
import {
  acceptReview, readReview, reviewReceipt, withdrawReview,
} from '../integrations/node/review-receiver.mjs';

// Bound the worker's lifetime even if its parent disappears mid-conversation.
setTimeout(() => process.exit(1), 30_000).unref();
const [, , operation, encoding] = process.argv;
const request = 'report-7';
const route = {
  database: 'desk.db', caseId: 'reviewtool', reviewer: 'mira',
  sender: 'build', recipient: 'release', task: 'job-7',
};
const slots = [{ id: 'brief', field: 'status' }, { id: 'audit', field: 'receipt_current' }];
const send = packet => process.stdout.write(JSON.stringify(packet) + '\n');

// This host uses lockstep framing. A second packet can arrive only after a probe.
// Keep the original bytes so the receiver can check UTF-8 and duplicate keys.
const input = process.stdin[Symbol.asyncIterator]();
async function receive() {
  let bytes = Buffer.alloc(0);
  while (bytes.length <= 4096) {
    const { value, done } = await input.next();
    if (done) break;
    bytes = Buffer.concat([bytes, value]);
    if (bytes.length <= 4097 && bytes.at(-1) === 10) return bytes.subarray(0, -1);
  }
  throw new Error('Missing or oversized local frame');
}

async function confirm(probe) {
  send(probe);
  return receive();
}

if (operation === 'withdraw') {
  send(withdrawReview(request, await receive(), route));
} else if (operation === 'receipt') {
  send(reviewReceipt(request, route));
} else {
  const host = {
    ...route, expected: readFileSync('expected.txt', 'ascii').trim(),
    feed: 'feed.json', pending: 'pending.json', packets: 'packets.json',
  };
  if (operation === 'accept') {
    send(await acceptReview(request, await receive(), slots, host, confirm, encoding));
  } else if (operation === 'read') {
    try {
      // The sender sees the probe, never the fields opened at the recipient.
      const cells = await readReview(request, slots, host, confirm);
      if (!isDeepStrictEqual(cells, [
        { id: 'brief', field: 'status', revision: 3, after: 'supported', now: 'unverified' },
        { id: 'audit', field: 'receipt_current', revision: 2, after: false, now: 'unverified' },
      ])) throw new Error('Unexpected local report');
    } catch (error) {
      if (error.message !== 'Review unavailable. Ask the host to refresh the review.') throw error;
      process.exitCode = 2;
    }
  } else {
    throw new Error('Unknown local operation');
  }
}
