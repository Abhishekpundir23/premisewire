/** Batch averages for a checked JSON-to-transport-to-JSON round trip. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from '../../integrations/node/challenge.mjs';
import { correctionSubmission, readCorrectionSubmission } from '../../integrations/node/correction-submission.mjs';
import { packCorrectionSubmission, unpackCorrectionSubmission } from '../../integrations/node/correction-frame.mjs';

const rows = JSON.parse(readFileSync(0, 'utf8')).map(({ conversation, stage, envelope }) =>
  [Buffer.from(envelope), conversation, stage]);
const adapters = {
  json(data, name, stage) {
    readCorrectionSubmission(data, name, stage);
    return data;
  },
  pws1(data, name, stage) {
    return unpackCorrectionSubmission(packCorrectionSubmission(data, name, stage), name, stage);
  },
  routed(data, name, stage) {
    const reply = readCorrectionSubmission(data, name, stage);
    return Buffer.from(encodeChallenge(correctionSubmission(reply, name, stage)));
  },
};

const times = { json: [], pws1: [], routed: [] };
const order = Object.keys(times);
for (let i = 0; i < 36; i++) {
  for (const method of order) {
    const roundtrip = adapters[method];
    const start = process.hrtime.bigint();
    for (const row of rows) assert.ok(roundtrip(...row).equals(row[0]));
    const elapsed = Number(process.hrtime.bigint() - start);
    if (i >= 6) times[method].push(Math.round(elapsed / rows.length));
  }
  order.push(order.shift());
}
console.log(JSON.stringify({ version: process.version, times }));
