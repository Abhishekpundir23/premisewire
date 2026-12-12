"""Review an earlier positive recommendation using the recipient's source records."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from premisewire import WireError, canonical, check_followup, trace_network

_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B = (_EXAMPLE / f"{name}.pwn" for name in ("before", "after"))
_PAIR = {"before": _A.read_text(encoding="utf-8"), "after": _B.read_text(encoding="utf-8")}
_SINGLE = """network 1 order
node desk ready
wire 1 dispatch
source clerk ready
clerk:1 + ready "Ready"
"""


class FollowupTest(unittest.TestCase):
    def test_three_actions_from_one_trace_and_no_source_text(self):
        report = trace_network(**_PAIR)
        original = canonical(report)
        for node, status, action in (
            ("docs", "supported", "keep"),
            ("qa", "supported", "refresh"),
            ("coordinator", "refuted", "withdraw"),
        ):
            expected = {
                "node": node,
                "action": action,
                "before": "supported",
                "after": status,
                "receipt_current": action == "keep",
                "missing": [],
                "origins": [] if node == "docs" else ["build"],
                "before_snapshot": report["before"]["fingerprint"],
                "after_snapshot": report["after"]["fingerprint"],
                "proposed": None,
                "matches": None,
            }
            self.assertEqual(check_followup(report, node, **_PAIR), expected)
            for proposal in ("keep", "refresh", "withdraw", "pause", "request", "abstain"):
                result = check_followup(report, node, **_PAIR, proposed=proposal)
                self.assertEqual(
                    result, expected | {"proposed": proposal, "matches": proposal == action}
                )
        self.assertEqual(canonical(report), original)

    def test_pause_for_unknown_and_conflict(self):
        for update, status in (
            ('clerk:2 - clerk:1 "Rechecking"', "unknown"),
            ('clerk:2 + !ready "Contrary report"', "conflict"),
        ):
            pair = {"before": _SINGLE, "after": _SINGLE + update}
            result = check_followup(trace_network(**pair), "desk", **pair, proposed="pause")
            self.assertTrue(result["matches"])
            self.assertEqual(result["after"], status)
            self.assertFalse(result["receipt_current"])
            self.assertEqual(result["missing"], [])
            self.assertEqual(result["origins"], ["desk"])

    def test_request_only_for_affected_branches(self):
        missing = ["release", "qa"]
        report = trace_network(**_PAIR, unavailable=missing)
        for node, absent in (("coordinator", ["qa", "release"]), ("qa", ["qa"])):
            result = check_followup(report, node, **_PAIR, unavailable=iter(missing))
            self.assertEqual(result["action"], "request")
            self.assertEqual(result["missing"], absent)
            self.assertIsNone(result["after"])
            self.assertFalse(result["receipt_current"])
        other = check_followup(report, "support", **_PAIR, unavailable=missing)
        self.assertEqual(other["action"], "keep")
        with self.assertRaises(WireError):
            check_followup(report, "qa", **_PAIR)

    def test_reject_invalid_proposals_and_nonpositive_baselines(self):
        report = trace_network(**_PAIR)
        for proposal in ("", "KEEP", "refresh ", "approve", True, {}, ["refresh"]):
            with self.assertRaises(WireError):
                check_followup(report, "qa", **_PAIR, proposed=proposal)
        for node in (None, ["qa"], "missing"):
            with self.assertRaises(WireError):
                check_followup(report, node, **_PAIR)
        for earlier in (
            _SINGLE.replace("+ ready", "+ !ready"),
            _SINGLE.partition("clerk:1")[0],
            _SINGLE + 'clerk:2 + !ready "No"',
        ):
            pair = {"before": earlier, "after": earlier}
            with self.assertRaisesRegex(WireError, "previously supported"):
                check_followup(trace_network(**pair), "desk", **pair)

    def test_replay_even_when_only_an_unrelated_row_is_altered(self):
        report = trace_network(**_PAIR)
        report["nodes"]["support"]["origins"] = ["qa"]
        with self.assertRaisesRegex(WireError, "differs"):
            check_followup(report, "coordinator", **_PAIR, proposed="withdraw")
        previous = trace_network(_PAIR["before"], _PAIR["before"])
        with self.assertRaisesRegex(WireError, "differs"):
            check_followup(previous, "qa", **_PAIR, proposed="keep")

    def test_cli_exit_codes_and_stdin(self):
        def run(data, *flags, code=0, before=_A):
            cmd = [
                sys.executable,
                "-m",
                "premisewire",
                "followup",
                "-",
                "qa",
                "--before",
                before,
                "--after",
                _B,
                *flags,
            ]
            proc = subprocess.run(
                cmd, input=data, capture_output=True, encoding="utf-8", timeout=10
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            if code == 2:
                self.assertEqual(proc.stdout, "")
                self.assertTrue(proc.stderr)
                return None
            self.assertEqual(proc.stderr, "")
            self.assertNotIn("Run 29", proc.stdout)
            return json.loads(proc.stdout)

        raw = canonical(trace_network(**_PAIR))
        self.assertIsNone(run(raw)["matches"])
        self.assertTrue(run(raw, "--proposed", "refresh")["matches"])
        self.assertFalse(run(raw, "--proposed", "keep", code=1)["matches"])
        self.assertFalse(run(raw, "--proposed", "abstain", code=1)["matches"])
        blocked = canonical(trace_network(**_PAIR, unavailable=["build"]))
        self.assertEqual(run(blocked, "--unavailable", "build")["action"], "request")
        run(blocked, code=2)
        run(raw, "--proposed", "deploy", code=2)
        run(raw, before="-", code=2)
        run('{"nodes":{},"nodes":{}}', code=2)
