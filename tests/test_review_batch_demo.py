"""The offline desk and its exported fixtures must agree with the individual checker."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import review_batch_demo as desk
from premisewire import canonical
from premisewire.recheck import assess_review


class ReviewBatchDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = desk.records()

    def test_shared_history_and_independent_access(self):
        self.assertEqual([s["revision"] for s in self.data["steps"]], list(range(2, 8)))
        first, rerun, failure, restored, outage, recovered = self.data["steps"]

        def row(step, key, profile="standard"):
            return next(r for r in step["decisions"][profile] if r["id"] == key)

        self.assertEqual(row(first, "handoff")["action"], "retain")
        self.assertEqual(row(rerun, "handoff")["changed"], ["receipt_current"])
        self.assertEqual(row(rerun, "archive")["action"], "retain")
        self.assertEqual(row(rerun, "receipt")["action"], "ask")
        self.assertEqual(row(rerun, "brief")["action"], "retain")
        for step in (failure, restored):
            self.assertEqual(row(step, "brief")["changed"], ["status"])
            self.assertEqual(row(step, "handoff")["changed"], ["receipt_current", "status"])
        self.assertEqual(row(outage, "brief")["action"], "wait")
        self.assertEqual(row(recovered, "brief")["reason"], "interrupted")
        for step in self.data["steps"]:
            self.assertEqual(row(step, "partner")["reason"], "denied")
            self.assertEqual(row(step, "support")["reason"], "unconfirmed")
            self.assertEqual(row(step, "handoff", "mismatch")["reason"], "mismatch")
            for key in ("brief", "archive", "support", "partner", "receipt"):
                self.assertEqual(row(step, key), row(step, key, "mismatch"))

    def test_all_decisions_match_single_checks_and_exported_choices(self):
        self.assertEqual(len(self.data["profiles"]), 5)
        self.assertEqual(len(self.data["notes"]), 6)
        for step in self.data["steps"]:
            for key, profile in self.data["profiles"].items():
                packet, notes = desk.fixtures(step["revision"], key)
                self.assertEqual(packet["digest"], step["digest"])
                self.assertEqual(packet["case"], "desk")
                self.assertEqual(len(packet["samples"]), step["revision"])
                expected = []
                for meta, note in zip(self.data["notes"], notes, strict=True):
                    self.assertEqual(meta["id"], note["id"])
                    self.assertEqual(meta["select"], note["select"])
                    self.assertEqual(meta["opening"], note["opening"]["revision"])
                    baseline = packet["samples"][meta["baseline"] - 1]
                    self.assertEqual(baseline["fingerprint"], note["baseline"])
                    for field in ("grant", "confirmed"):
                        self.assertEqual(note[field], profile["access"][note["id"]][field])
                    name = note.pop("id")
                    decision = assess_review(
                        packet, case_id="desk", expected=step["digest"], **note
                    )
                    expected.append(dict(id=name, **decision))
                self.assertEqual(step["decisions"][key], expected)

    def test_exported_synthetic_feed_and_notes_round_trip_through_cli(self):
        with TemporaryDirectory() as folder:
            for revision, profile in [(3, "standard"), (7, "verified"), (4, "missing")]:
                target = self.data["steps"][revision - 2]
                for name in ("notes", "feed"):
                    args = ["--emit", name]
                    if profile != "standard":
                        args += ["--revision", str(revision), "--profile", profile]
                    output = subprocess.check_output(
                        [sys.executable, "-m", "examples.review_batch_demo", *args], timeout=20
                    )
                    self.assertEqual(output, (canonical(json.loads(output)) + "\n").encode())
                    Path(folder, name).write_bytes(output)
                command = [
                    sys.executable,
                    "-m",
                    "premisewire",
                    "observer",
                    "recheck-batch",
                    Path(folder, "feed"),
                    "--case",
                    "desk",
                    "--expected",
                    target["digest"],
                    "--notes",
                    Path(folder, "notes"),
                ]
                result = subprocess.run(command, capture_output=True, timeout=20, check=False)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(json.loads(result.stdout), target["decisions"][profile])

    def test_static_page_omits_capture_values_and_binds_executable_content(self):
        page = subprocess.check_output(
            [sys.executable, "-m", "examples.review_batch_demo"], timeout=20
        ).decode()
        self.assertEqual(page, desk.render())
        raw = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(raw), self.data)
        for term in ("fingerprint", "supported", "refuted", "run_id", "samples", "repository"):
            self.assertNotIn(term, raw)
        for step in self.data["steps"]:
            for decisions in step["decisions"].values():
                for row in decisions:
                    self.assertEqual(set(row), {"id", "action", "reason", "changed"})
                    if row["reason"] != "changed":
                        self.assertEqual(row["changed"], [])
        self.assertNotIn("innerHTML", page)
        self.assertNotRegex(page, r"https?://")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        text = "</script><script>__SCRIPT_HASH__"
        with patch.object(desk, "records", return_value={"text": text}):
            self.assertNotIn(text, desk.render())
