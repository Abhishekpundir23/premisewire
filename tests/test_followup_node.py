"""Cross-check a Node recipient against Python replay of the frozen receiver histories."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from experiments.receiver.cases import cases
from premisewire import canonical, capture_network, check_followup, trace_network

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_PROPOSALS = (None, "keep", "refresh", "withdraw", "pause", "request", "abstain")
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { checkFollowup } from './integrations/node/check-followup.mjs';
    const rows = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _handoff(before, after, unavailable=()):
    first = capture_network(before)["fingerprint"]
    last = capture_network(after, unavailable=unavailable)["fingerprint"]
    report = trace_network(before, after, unavailable=unavailable)
    return report, first, last


@unittest.skipUnless(_supported(), "Node.js 22+ required for the follow-up check")
class FollowupNodeTest(unittest.TestCase):
    def check(self, rows, script):
        run = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + script],
            input=json.dumps(rows),
            cwd=_ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_every_case_and_proposal(self):
        rows = []
        for case in cases():
            pair = {k: case[k] for k in ("before", "after", "unavailable")}
            report, first, last = _handoff(**pair)
            target = case["target"]
            expected = [check_followup(report, target, **pair, proposed=p) for p in _PROPOSALS]
            self.assertEqual(expected[0]["action"], case["expected"])
            rows.append([canonical(report), first, last, target, expected])
        self.assertEqual(len(rows), 60)
        self.check(
            rows,
            """
            for (const [wire, before, after, node, answers] of rows) {
              assert.deepEqual(checkFollowup(wire, before, after, node), answers[0]);
              const bytes = Buffer.from(wire + '\\n');
              for (const answer of answers) {
                const result = checkFollowup(bytes, before, after, node, answer.proposed);
                assert.deepEqual(result, answer);
              }
            }
        """,
        )

    def test_invalid_arguments_wrong_pins_and_tampered_unrelated_record(self):
        row = next(c for c in cases() if c["workflow"] == "parcel" and c["expected"] == "withdraw")
        pair = {k: row[k] for k in ("before", "after", "unavailable")}
        report, first, last = _handoff(**pair)
        original = canonical(report)
        report["nodes"]["invoice"]["origins"] = ["dispatch"]
        self.check(
            [original, first, last, canonical(report)],
            """
            const [wire, before, after, altered] = rows;
            const args = [wire, before, after];
            assert.equal(checkFollowup(...args, 'dispatch').action, 'withdraw');
            for (const node of ['missing', 'constructor', true, ['dispatch'], null]) {
              assert.throws(() => checkFollowup(...args, node));
            }
            for (const step of ['', 'KEEP', 'keep ', 'approve', true, {}, ['keep']]) {
              assert.throws(() => checkFollowup(...args, 'dispatch', step));
            }
            assert.throws(() => checkFollowup(wire, after, before, 'dispatch'));
            assert.throws(() => checkFollowup(wire, before, '0'.repeat(64), 'dispatch'));
            assert.throws(() => checkFollowup(altered, before, after, 'dispatch'));
        """,
        )

    def test_all_non_positive_baselines(self):
        rows = []
        for status in ("refuted", "unknown", "conflict"):
            row = next(c for c in cases() if c["status"] == status)
            report, first, last = _handoff(row["after"], row["after"])
            rows.append([canonical(report), first, last, row["target"]])
        self.check(
            rows,
            """
            for (const args of rows) {
              assert.throws(() => checkFollowup(...args), /previously supported/);
            }
        """,
        )
