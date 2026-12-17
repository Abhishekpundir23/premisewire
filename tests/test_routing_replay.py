"""Replay the private research bundle without a tokenizer, weights or network."""

import hashlib
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from experiments.routing.score import load, score
from experiments.routing.study import ARMS, questions
from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.protocol import decode

_ROOT = Path(__file__).resolve().parents[1]
_DIR = _ROOT / "experiments" / "routing"
_NODE = shutil.which("node")


class RoutingReplay(unittest.TestCase):
    def test_rescore_archived_calls_without_inference(self):
        checksums = (_DIR / "RESULTS.md").read_text(encoding="utf-8")
        for size in ("0.6B", "1.7B"):
            with self.subTest(size=size):
                archive = _DIR / f"results-{size}.json"
                self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(), checksums)
                report = score(load(archive), details=True)
                self.assertEqual(report["model"], size)
                self.assertEqual(len(report["details"]), 64)
                output = (canonical(report) + "\n").encode()
                self.assertIn(hashlib.sha256(output).hexdigest(), checksums)
                self.assertEqual(
                    report["splits"]["heldout"]["methods"]["deterministic"]["exact"], 48
                )
                for q in questions():
                    if q.grant not in ("both", q.select) or q.confirmed != q.select:
                        choices = report["details"][q.key]["choices"]
                        # Withheld records have identical prompts for these two presentations.
                        self.assertEqual(choices["jobs"]["label"], choices["fields"]["label"])

    def test_public_replay_command_yields_the_same_report(self):
        archive = _DIR / "results-1.7B.json"
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.routing.score", archive],
            cwd=_ROOT,
            timeout=30,
        )
        report = decode(raw)
        self.assertNotIn("details", report)
        self.assertEqual(report["model"], "1.7B")
        for split, n in (("heldout", 48), ("development", 16)):
            for arm in ARMS:
                self.assertEqual(report["splits"][split]["methods"][arm]["rotations"], n * 7)

    @unittest.skipUnless(_NODE, "Node.js required for the second reader")
    def test_node_checks_the_same_baselines_and_actions_as_the_python_host(self):
        cases = []
        for q in questions():
            prefix = build_feed(case_id=q.group, samples=q.samples[: q.opening])
            feed = build_feed(case_id=q.group, samples=q.samples)
            host = dict(
                caseId=q.group,
                expected=feed["digest"],
                opening=dict(
                    case=q.group,
                    revision=q.opening,
                    digest=prefix["digest"],
                    fingerprint=q.samples[q.opening - 1]["fingerprint"],
                ),
                baseline=q.samples[q.baseline - 1]["fingerprint"],
                select=q.select,
                grant=q.grant,
                confirmed=q.confirmed,
            )
            cases.append([feed, host, q.guidance])
        program = """
            import { readFileSync } from 'node:fs';
            import assert from 'node:assert/strict';
            import { assessReview } from './integrations/node/recheck.mjs';
            const cases = JSON.parse(readFileSync(0, 'utf8'));
            for (const [feed, options, decision] of cases) {
              assert.deepEqual(assessReview(feed, options), decision);
            }
            assert.equal(cases.length, 64);
        """
        subprocess.run(
            [_NODE, "--input-type=module", "-e", program],
            cwd=_ROOT,
            input=canonical(cases),
            text=True,
            check=True,
            timeout=30,
        )
