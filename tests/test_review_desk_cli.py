"""Installed commands for a trusted local desk."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_updates_demo import _history, _notes
from premisewire import canonical
from premisewire.observer import build_feed


class DisplayCommands(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.db = root / "review #.db"
        self.feed = root / "R2.json"
        self.notes = root / "notes.json"
        self.shown = root / "shown.json"
        samples = _history()
        self.items = [n | dict(version=1) for n in _notes(samples)]
        self.packet = build_feed(case_id="desk", samples=samples[:2])
        self.feed.write_text(canonical(self.packet))
        self.notes.write_text(canonical(self.items))
        self.case = ["--case", "desk"]
        self.pin = ["--expected", self.packet["digest"]]
        self.host = [*self.case, "--reviewer", "mira"]
        self.run_cli("tracked", "init", self.db)
        self.run_cli("observer", "apply", self.db, self.feed, *self.case, *self.pin)

    def run_cli(self, *args, code=0, data=""):
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            input=data,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertIn("premisewire", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual(result.stdout, canonical(rows) + "\n")
        return rows

    def prepare(self, feed, notes, **kwargs):
        return self.run_cli(
            "observer",
            "prepare-display",
            self.db,
            feed,
            *self.host,
            *self.pin,
            "--notes",
            notes,
            **kwargs,
        )

    def confirm(self, shown, **kwargs):
        return self.run_cli(
            "observer", "confirm-display", self.db, *self.host, "--shown", shown, **kwargs
        )

    def test_partial_retry_and_unchanged_head(self):
        before = self.run_cli("observer", "head", self.db, *self.case)
        q = self.prepare("-", self.notes, code=1, data=self.feed.read_text())
        self.assertEqual([r["attention"] for r in q], ["new"] * 3)
        first = [dict(id=q[0]["id"], ticket=q[0]["ticket"])]
        self.shown.write_text(canonical(first))
        self.assertEqual(self.confirm(self.shown), [dict(id="brief", outcome="saved")])
        self.assertEqual(
            self.confirm("-", data=canonical(first)), [dict(id="brief", outcome="duplicate")]
        )
        again = self.prepare(self.feed, "-", code=1, data=self.notes.read_text())
        self.assertEqual([r["attention"] for r in again], ["open", "new", "new"])
        self.assertEqual(self.run_cli("observer", "head", self.db, *self.case), before)

    def test_held_rows_skip_input_and_invalid_batches_do_not_issue_partial_results(self):
        denied = [row | dict(grant="none") for row in self.items]
        missing = self.feed.with_name("absent")
        result = self.prepare(missing, "-", data=canonical(denied), code=1)
        self.assertTrue(all(row["action"] == "deny" for row in result))
        self.prepare(missing, "-", data=canonical(self.items), code=2)
        supplied = [dict(id=row["id"], ticket=row["ticket"]) for row in result]
        supplied[-1]["ticket"] = supplied[0]["ticket"]
        self.confirm("-", data=canonical(supplied), code=2)
        self.assertEqual(self.prepare(missing, "-", data=canonical(denied), code=1), result)

    def test_clear_display_exits_zero(self):
        from premisewire.observer import RunObserver

        head = RunObserver(self.db).head(case_id="desk")
        current = self.items[0] | dict(opening=head, baseline=head["fingerprint"])
        self.assertEqual(
            self.prepare(self.feed, "-", data=canonical([current]))[0]["attention"], "clear"
        )

    def test_bad_options_and_duplicate_json_keys(self):
        self.prepare("-", "-", code=2)
        for op, body in [
            ("prepare-display", [self.feed, *self.pin, "--notes", self.notes]),
            ("confirm-display", ["--shown", self.shown]),
        ]:
            prefix = ["observer", op, self.db, *body, *self.case]
            self.run_cli(*prefix, code=2)
            self.run_cli(*prefix, "--reviewer", "mira", "--reviewer", "dev", code=2)
        for raw in ("[]", "null", '[{"ticket":"x","ticket":"y"}]', canonical(self.items)):
            self.confirm("-", data=raw, code=2)
