"""Each desk checks the other implementation's cache, transfer and claimed outcomes."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from examples.journal_cache_demo import run
from premisewire import Journal, canonical, parse

PEER = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { Watch } from './integrations/node/watch.mjs';
const input = JSON.parse(readFileSync(0, 'utf8'));
const {policy, receiver} = input;
const from = hex => Buffer.from(hex, 'hex');
const other = new Journal({policy, receiver: input.cache_receiver});
const audio = other.apply(from(input.cache_frame), {target: input.cache_pin});
const front = new Journal({policy, receiver})
  .apply(from(input.opening_frame), {target: input.opening_pin});
const view = new Watch(front, ['start']);
const reverse = audio.update({cached: true});
const messages = {};
for (const [mode, row] of Object.entries(input.cases)) {
  const frame = from(row.cached), target = row.target;
  const verified = view.advance(frame, {target, cache: audio});
  const closing = verified.watch.journal;
  assert.deepEqual(verified.report, row.report);
  assert.deepEqual(verified.watch.receipt('start'), row.receipt);
  assert.deepEqual(closing.update({since: front.pin}), from(row.inline));
  assert.deepEqual(closing.update({since: front.pin, cached: true}), frame);
  assert.equal(closing.apply(frame, {target, cache: audio}), closing);
  assert.throws(() => front.apply(frame, {target: audio.pin, cache: audio}));
  // Reverse direction. The front desk's evidence supplies the audio desk's single save.
  const back = other.apply(reverse, {target: audio.pin, cache: closing});
  assert.deepEqual(back.update(), from(input.cache_frame));
  messages[mode] = closing.update({}).toString('hex');
}
process.stdout.write(JSON.stringify({messages, reverse: reverse.toString('hex')}));
"""


@unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
class JournalCachePeers(unittest.TestCase):
    def test_checked_caches_work_in_both_directions_for_all_three_histories(self):
        data = run()
        result = subprocess.run(
            ["node", "--input-type=module", "-e", PEER],
            cwd=Path(__file__).resolve().parents[1],
            input=canonical(data).encode(),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[:1800])
        peer = json.loads(result.stdout)
        policy, _ = parse(data["source"])
        empty = Journal(policy, data["cache_receiver"])
        reverse = bytes.fromhex(peer["reverse"])
        self.assertEqual(set(peer["messages"]), {"separate", "atomic", "gap"})
        for name, message in peer["messages"].items():
            first = Journal(policy, data["receiver"])
            front = first.apply(bytes.fromhex(message), target=data["cases"][name]["target"])
            back = empty.apply(reverse, target=data["cache_pin"], cache=front)
            self.assertEqual(back.update().hex(), data["cache_frame"])
            self.assertEqual(back.snapshot, front.snapshot)
            self.assertNotEqual(back.pin, front.pin)
