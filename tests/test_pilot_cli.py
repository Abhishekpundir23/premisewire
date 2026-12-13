"""End-to-end pilot checks against the installed CLI, including local HTML assets."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from premisewire.pilot import freeze_pilot
from premisewire.pilot_demo import demo_plan


class PilotCommands(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.frozen = freeze_pilot(demo_plan())
        self.args = [self.save("pilot", self.frozen), "--expect", self.frozen["digest"]]

    def save(self, name, data):
        path = self.root / (name + ".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def cli(self, *args, data=b"", error=None):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "pilot", *args],
            input=data,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, 2 if error else 0, p.stderr)
        if error:
            self.assertIn(error, p.stderr.decode())
            self.assertNotIn(b"Traceback", p.stderr)
            self.assertFalse(p.stdout)
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def test_demo_sheet_replay_and_offline_pages(self):
        plan = self.cli("demo")
        self.assertEqual(json.loads(self.cli("freeze", "-", data=plan)), self.frozen)
        sheet = json.loads(self.cli("sheet", *self.args))
        self.assertEqual((sheet["scope"], len(sheet["cases"])), ("development", 12))
        for op in (["sheet"], ["report"], ["replay", "run-02-2"]):
            page = self.cli(*op[:1], *self.args, *op[1:], "--format", "html")
            self.assertIn(b"<!doctype html>", page.lower())
            self.assertIn(b"Content-Security-Policy", page)
        change = json.loads(self.cli("replay", *self.args, "run-02-2"))
        self.assertEqual(change["before"]["status"], change["after"]["status"])
        self.assertIs(change["receipt_current"], False)
        self.cli("replay", *self.args, "run-10-1", error="excluded case")

    def test_separate_answers_and_verification_require_the_same_inputs(self):
        args = [*self.args, "--scope", "all"]
        for scope, n in (("development", 12), ("holdout", 6)):
            form = json.loads(
                self.cli("sheet", *self.args, "--scope", scope, "--format", "reviews")
            )
            self.assertEqual(len(form["reviews"]), n)
            form["reviews"][0]["status"] = "refuted"
            args.extend(["--reviews", self.save(scope, form)])
        data = self.cli("report", *args)
        report = json.loads(data)
        self.assertEqual(report["summary"]["status_labels"], 2)
        self.assertLess(report["summary"]["status_matches"], 2)
        verified = json.loads(self.cli("verify", *args, "-", data=data))
        self.assertEqual(verified, dict(verified=True, scope="all", pilot=self.frozen["digest"]))
        self.cli("verify", *args[:-2], "-", data=data, error="differs from replay")
        self.cli("report", *args, *args[-2:], error="duplicate")
        self.cli("report", self.args[0], "--expect", "0" * 64, error="expected digest")

    def test_pinned_plan_reads_only_named_files_and_one_stdin(self):
        plan = demo_plan()
        args = [
            "plan",
            "--repository",
            plan["repository"],
            "--workflow-id",
            str(plan["workflow_id"]),
            "--require",
            "Tests",
            "--require",
            "Build",
        ]
        a, b = plan["cases"][:2]
        for case in (b, a):
            args.extend(
                [
                    "--pair",
                    case["id"],
                    str(case["run_id"]),
                    case["sha"],
                    self.save(case["id"], case["before"]),
                    "-" if case == a else self.save("after", b["after"]),
                ]
            )
        parsed = json.loads(self.cli(*args, data=json.dumps(a["after"]).encode()))
        self.assertEqual(parsed, plan | dict(cases=[a, b]))
        self.cli(*args[:-2], "-", "-", data=b"{}", error="at most one")
        self.cli(*args[:-4], "2.3", *args[-3:], error="integer run ID")
        self.cli("freeze", "-", data=b'{"cases":[],"cases":[]}', error="duplicate")
