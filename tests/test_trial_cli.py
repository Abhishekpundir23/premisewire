"""Installed operator commands, separate files and visible CLI failures."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from premisewire.pilot import freeze_pilot, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan
from premisewire.trial import design_trial


class TrialCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.pilot = freeze_pilot(demo_plan())
        self.design = design_trial(self.pilot, expected=self.pilot["digest"], reviewers=["a", "b"])
        self.args = [
            self.save("frozen", self.pilot),
            self.save("design", self.design),
            "--expect",
            self.design["digest"],
        ]

    def save(self, key, data):
        path = self.folder / (key + ".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def cli(self, *args, data=b"", error=None):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "trial", *args],
            input=data,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, 2 if error else 0, p.stderr)
        if error:
            self.assertFalse(p.stdout)
            self.assertIn(error, p.stderr.decode())
            self.assertNotIn(b"Traceback", p.stderr)
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def test_roundtrip_two_reviewers_and_labeled_report(self):
        design = self.cli(
            "design",
            "-",
            "--expect",
            self.pilot["digest"],
            "--reviewer",
            "b",
            "--reviewer",
            "a",
            data=json.dumps(self.pilot).encode(),
        )
        self.assertEqual(json.loads(design), self.design)
        args = [*self.args]
        for alias in self.design["reviewers"]:
            task = ["task", *self.args, "--reviewer", alias]
            t = json.loads(self.cli(*task))
            form = json.loads(self.cli(*task, "--format", "responses"))
            self.assertEqual(form["task"], t["digest"])
            form["responses"][0]["history"] = [
                dict(status="refuted", receipt_current=alias == "a", elapsed_ms=None)
            ]
            args.extend(["--responses", self.save(alias, form)])
            page = self.cli(*task, "--format", "html")
            self.assertIn(t["digest"].encode(), page)
            self.assertIn(b"Content-Security-Policy", page)

        labels = review_template(pilot_sheet(self.pilot, expected=self.pilot["digest"]))
        label = next(v for v in labels["reviews"] if v["id"] == form["responses"][0]["id"])
        label.update(status="refuted", receipt_current=False)
        args.extend(["--reference", self.save("ref", labels)])
        report = self.cli("report", *args)
        self.assertEqual(json.loads(report)["summary"]["paired_errors"], dict(manual=1, assisted=0))
        self.assertIn(b"Content-Security-Policy", self.cli("report", *args, "--format", "html"))
        checked = json.loads(self.cli("verify", *args, "-", data=report))
        self.assertEqual(checked, dict(verified=True, design=self.design["digest"], observed=False))
        self.cli("verify", *args[:-2], "-", data=report, error="differs from replay")
        self.cli("verify", *args, "--observed", "-", data=report, error="differs from replay")

    def test_resume_needs_one_matching_prior_file_and_html(self):
        task = ["task", *self.args, "--reviewer", "a"]
        original = json.loads(self.cli(*task, "--format", "responses"))
        original["responses"][0]["history"].append(
            dict(status="unknown", receipt_current=False, elapsed_ms=813)
        )
        path = self.save("prior", original)
        page = self.cli(*task, "--resume", path, "--format", "html")
        self.assertIn(b'"elapsed_ms":813', page)
        self.cli(*task, "--resume", path, error="requires one")
        self.cli(
            *task, "--resume", path, "--resume", path, "--format", "html", error="requires one"
        )
        self.cli(*task[:-1], "b", "--resume", path, "--format", "html", error="reviewer")
        self.cli(*task, "--resume", "-", "--format", "html", data=b"null", error="prior response")

    def test_wrong_reviewer_and_multiple_stdin_are_errors(self):
        self.cli("task", *self.args, "--reviewer", "a", "--reviewer", "b", error="exactly one")
        self.cli("task", *self.args, "--reviewer", "nobody", error="unknown trial reviewer")
        self.cli("report", *self.args, "--obs", error="unrecognized arguments")
        self.cli("report", "-", "-", "--expect", "x", data=b"{}", error="one trial input")
        self.cli("report", *self.args, "--responses", "-", data=b'{"a":1,"a":2}', error="duplicate")
        self.cli("report", *self.args, "--responses", "-", data=b"null", error="JSON object")
