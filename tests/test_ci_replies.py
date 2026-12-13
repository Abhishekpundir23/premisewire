"""Reproduce the delayed QA pilot from offline, selected-job captures."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.ci_replies import network_source, report
from experiments.reruns import _export
from premisewire import WireError, canonical, capture_network, verify_reply
from premisewire.github import capture_run, from_capture, from_run

_SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "ci_replies.py"
_REQUIRED = ["Tests", "Build"]


def _capture(build, tests, attempt=1):
    raw = _export(attempt, (build, tests, "success"))
    return capture_run(raw, raw["headSha"], _REQUIRED)


class CIRepliesTest(unittest.TestCase):
    def setUp(self):
        self.pending = _capture("in_progress", "queued")
        self.partial = _capture("success", "in_progress")
        self.complete = _capture("success", "success")

    def test_revalidated_capture_reproduces_run_source(self):
        for tests in ("missing", "queued", "success", "timed_out", "cancelled"):
            raw = _export(2, ("success", tests, "success"))
            saved = capture_run(raw, raw["headSha"], _REQUIRED)
            expected = from_run(raw, raw["headSha"], _REQUIRED)
            self.assertEqual(from_capture(saved).encode(), expected.encode())
            self.assertNotIn("Docs", expected)
            with self.assertRaises(WireError):
                from_capture(saved | {"fingerprint": "0" * 64})
            with self.assertRaises(WireError):
                from_capture(raw)

    def test_new_evidence_changes_the_receipt_even_when_actions_match(self):
        with patch("examples.ci_replies.verify_reply", wraps=verify_reply) as verify:
            result = report(self.pending, self.partial, self.complete)
        expected = capture_network(network_source(self.complete))
        self.assertEqual(set(result["simulated_nodes"]), set(expected["nodes"]) - {"build"})
        self.assertEqual(expected["nodes"]["build"]["snapshot"], self.complete["snapshot"])
        self.assertEqual(
            [c.kwargs["expected_latest"] for c in verify.call_args_list],
            [expected["fingerprint"]] * 2,
        )
        self.assertEqual(
            result["build"], dict(before="unknown", reviewed="unknown", latest="supported")
        )
        self.assertEqual(result["before_to_reviewed"]["changed_jobs"], ["Build", "Tests"])
        self.assertEqual(result["before_to_reviewed"]["new_evidence"], ["Build"])
        self.assertEqual(result["reviewed_to_latest"]["new_evidence"], ["Tests"])
        first, delayed = result["deliveries"]
        self.assertEqual([first["request"], delayed["request"]], ["qa-later", "qa-early"])
        self.assertEqual([first["state"], delayed["state"]], ["current", "stale"])
        self.assertEqual(delayed["origins"], ["build"])
        self.assertEqual(delayed["issued_action"], "refresh")
        self.assertTrue(delayed["same_action"])
        self.assertEqual(first["reviewed_receipt"], delayed["latest_receipt"])
        self.assertNotEqual(first["reviewed_receipt"], delayed["reviewed_receipt"])
        for text in ("Lab approved", "job 100", "Run 28", "Guide reviewed"):
            self.assertNotIn(text, canonical(result))

    def test_missing_jobs_and_status_updates_do_not_manufacture_evidence(self):
        missing = _capture("success", "missing")
        result = report(missing, missing, missing)
        self.assertEqual(result["reviewed_to_latest"]["kind"], "replay")
        self.assertEqual(result["reviewed_to_latest"]["unresolved"], ["Tests"])
        self.assertEqual(result["build"]["latest"], "unknown")
        self.assertTrue(all(d["current"] for d in result["deliveries"]))
        result = report(self.pending, self.partial, _capture("success", "skipped"))
        self.assertEqual(result["reviewed_to_latest"]["changed_jobs"], ["Tests"])
        self.assertEqual(result["reviewed_to_latest"]["new_evidence"], [])
        self.assertNotEqual(result["captures"]["reviewed"], result["captures"]["latest"])
        self.assertTrue(result["deliveries"][1]["current"])
        result = report(self.pending, self.partial, _capture("success", "failure"))
        self.assertEqual(result["reviewed_to_latest"]["blockers"], ["Tests"])
        self.assertEqual(result["build"]["latest"], "refuted")
        self.assertEqual(result["deliveries"][1]["latest_status"], "supported")

    def test_check_both_links_even_when_all_checks_are_unknown(self):
        other = _capture("queued", "queued", 2)
        queued = _capture("queued", "queued")
        for captures in (
            (self.pending, other, other),
            (self.pending, self.pending, other),
            (self.pending, queued, self.pending),
            (queued, self.pending, queued),
            (self.pending, self.partial, self.pending),
            (self.pending, self.partial, self.complete | {"receipt": {}}),
            (self.pending, {}, self.complete),
        ):
            with self.assertRaises(WireError):
                report(*captures)

    def test_script_accepts_only_three_capture_files_and_omits_paths(self):
        def run(*paths):
            return subprocess.run(
                [sys.executable, _SCRIPT, *paths], capture_output=True, encoding="utf-8", timeout=10
            )

        with TemporaryDirectory() as tmp:
            a, b, c = (Path(tmp) / f"private-{i}.json" for i in range(3))
            for file, record in zip(
                (a, b, c), (self.pending, self.partial, self.complete), strict=True
            ):
                file.write_text(canonical(record), encoding="utf-8")
            valid = run(a, b, c)
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertEqual(
                valid.stdout, canonical(report(self.pending, self.partial, self.complete)) + "\n"
            )
            self.assertNotIn("private-", valid.stdout)
            self.assertEqual(run(a, a, c).returncode, 0)
            b.write_text('{"format":0,"format":1}', encoding="utf-8")
            for paths in ((a, c), (a, b, c), (a, a, a, a), (c, a, a)):
                invalid = run(*paths)
                self.assertEqual(invalid.returncode, 2)
                self.assertEqual(invalid.stdout, "")
                self.assertNotIn("Traceback", invalid.stderr)
