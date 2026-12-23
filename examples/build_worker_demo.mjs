/** Reader for the trusted synthetic inputs supplied by build_worker_demo.py. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  buildWorkerChannel, refreshBuildFromWorker, verifyBuildFromWorker,
} from '../integrations/node/build-worker.mjs';
import { encodeChallenge as encode } from '../integrations/node/challenge.mjs';

function canonicalInput(bytes) {
  const value = JSON.parse(bytes);
  if (!bytes.equals(Buffer.from(encode(value)))) throw new Error('Expected canonical host input');
  return value;
}

const { previous, explanation, left, expected, bookmark, earlier } = canonicalInput(readFileSync(0));
const right = [left[0], left.at(-1)];
function authority() {
  const bytes = readFileSync('reader.json');
  if (bytes.length > 4096) throw new Error('Oversized host decision');
  return canonicalInput(bytes);
}
const channel = buildWorkerChannel(process.argv[2]);
let requests = 0, replies = 0;
async function exchange(request) {
  requests++;
  const response = await channel(request);
  replies++;
  return response;
}

const inputs = [
  Buffer.from(previous), Buffer.from(explanation), left, right,
  expected, bookmark, authority, exchange,
];
const result = await refreshBuildFromWorker(...inputs);
const packet = encode(result);
if (result.current) {
  const verified = await verifyBuildFromWorker(Buffer.from(packet), ...inputs);
  assert.deepEqual(verified, result);
}
if (earlier !== null) {
  await assert.rejects(verifyBuildFromWorker(Buffer.from(earlier), ...inputs),
    /Refresh differs from the local authority or archive/);
  // A transport failure must not count as proof that the old reply was stale.
  assert.equal(replies, 3);
}

const review = { status: result.status, evidence: result.current?.updated.evidence ?? null, requests };
process.stdout.write(encode({ packet, review, old_rejected: earlier !== null }));
