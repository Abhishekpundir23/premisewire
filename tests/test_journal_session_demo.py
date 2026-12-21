"""Verify the maintenance handoff in Python and an independent Node.js reader."""

import json
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from examples import journal_session_demo as demo
from premisewire import Journal, canonical, parse, receipt


def output(*args):
    with redirect_stdout(StringIO()) as stream:
        demo.main(args)
    return stream.getvalue()


class MaintenanceDemo(unittest.TestCase):
    def test_restart_preserves_the_hold_without_repeating_the_save(self):
        data = json.loads(output("--json"))
        self.assertEqual(data["extra_saves_on_retry"], 0)
        report = data["report"]
        self.assertEqual(report["events"], 2)
        self.assertTrue(report["complete"])
        self.assertEqual([s["events"] for s in report["steps"]], [["tablet:1"], ["tablet:2"]])
        self.assertEqual(
            [s["changes"]["close"]["status"] for s in report["steps"]],
            ["conflict", "supported"],
        )
        policy, events = parse(demo.SOURCE)
        self.assertEqual(data["receipt"], receipt(policy, events[:1], "close"))
        self.assertEqual(data["receipt"], receipt(policy, events, "close"))
        rows = [dict(kind="commit", events=[e.id]) for e in events]
        journal = Journal(policy, "wo-214", events, boundaries=rows)
        self.assertEqual(journal.pins[1:], (report["since"], data["fault_pin"], report["target"]))
        findings = journal.visibility("close", since=report["since"])["findings"]
        self.assertEqual(report["answers"]["close"]["findings"], findings)
        self.assertEqual((findings["conflict"], findings["returned"]), ("yes", "yes"))
        self.assertEqual(canonical(data) + "\n", output("--json"))

    def test_operator_can_see_the_interruption(self):
        text = output()
        self.assertIn("WO-214", text)
        self.assertIn("Retrying added 0 saves", text)
        self.assertIn("2 updates recovered", text)
        self.assertIn("on hold between saves", text)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
    def test_node_reconstructs_the_exported_exchange(self):
        script = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { Watch } from './integrations/node/watch.mjs';
const data = JSON.parse(readFileSync(0, 'utf8'));
const { policy, receiver, report, receipt } = data;
const [opening, fault, fixed] = data.frames.map(hex => Buffer.from(hex, 'hex'));
const { since, target } = report;
const prior = new Journal({ policy, receiver }).apply(opening, { target: since });
const held = prior.apply(fault, { target: data.fault_pin });
assert.equal(held.apply(fault, { target: data.fault_pin }), held);
const end = held.apply(fixed, { target });
const { watch, report: replay } = Watch.replay(end, ['close'], { since, target });
assert.deepEqual(replay, report);
assert.deepEqual(watch.receipt('close'), receipt);
assert.deepEqual(new Watch(prior, ['close']).receipt('close'), receipt);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1],
            input=output("--json").encode(),
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[:1800])
