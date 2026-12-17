"""Exercise cause handoffs via real operator commands and private file inputs."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_updates_demo import fixtures
from premisewire import canonical
from premisewire.observer import RunObserver
from premisewire.review_cause import explain_review
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


class CauseCLI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.feed, notes = fixtures()
        self.note = dict(notes[0], version=1)
        self.source = self.root / "run.json"
        self.metadata = self.root / "note.json"
        self.source.write_text(canonical(self.feed))
        self.metadata.write_text(canonical(self.note))
        self.host = dict(case_id="desk", reviewer="mira", expected=self.feed["digest"])
        self.args = ["--case", "desk", "--expected", self.feed["digest"], "--reviewer", "mira"]
        self.wire = canonical(explain_review(self.feed, note=self.note, **self.host)) + "\n"

    def cli(self, cmd, *args, data=b"", success=True):
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", "observer", cmd, *args],
            capture_output=True,
            input=data,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0 if success else 2, result)
        if success:
            self.assertFalse(result.stderr)
            return result.stdout.decode()
        self.assertFalse(result.stdout)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertIn(b"premisewire", result.stderr)
        self.assertNotIn(self.wire.encode(), result.stderr)

    def test_python_cli_roundtrip(self):
        receiver = [self.source, *self.args, "--note", self.metadata]
        wire = self.cli("explain-review", *receiver)
        self.assertEqual(wire, self.wire)
        self.assertEqual(
            self.cli("verify-cause", *receiver, "--packet", "-", data=wire.encode()), wire
        )
        packet = self.root / "wire"
        packet.write_text(wire)
        self.assertEqual(
            self.cli(
                "verify-cause",
                "-",
                *self.args,
                "--note",
                self.metadata,
                "--packet",
                packet,
                data=self.source.read_bytes(),
            ),
            wire,
        )
        self.assertEqual(
            self.cli(
                "explain-review",
                self.source,
                *self.args,
                "--note",
                "-",
                data=self.metadata.read_bytes(),
            ),
            wire,
        )

    def test_reject_substitution_and_noncanonical_packets(self):
        for data in (
            self.wire.replace('"revision":4', '"revision":5').encode(),
            self.wire.encode() + b"\n",
            b"X" * 1025,
        ):
            self.cli(
                "verify-cause",
                self.source,
                *self.args,
                "--note",
                self.metadata,
                "--packet",
                "-",
                data=data,
                success=False,
            )

    def test_invalid_sources_and_duplicate_flags(self):
        for args in (
            ["-", "--note", "-"],
            [self.source, "--pending", self.metadata],
            [self.source, "--database", self.root / "missing.db", "--note", self.metadata],
            [self.source, "--pending", self.metadata, "--note", self.metadata],
            [self.source, "--reviewer", "bob", "--note", self.metadata],
        ):
            self.cli("explain-review", *self.args, *args, success=False)
        self.cli(
            "verify-cause", self.source, *self.args, "--note", "-", "--packet", "-", success=False
        )
        self.cli(
            "verify-cause",
            self.source,
            *self.args,
            "--note",
            self.metadata,
            "--packet",
            "-",
            "--packet",
            "-",
            success=False,
        )

    def test_revocation_avoids_opening_feed(self):
        self.source.unlink()
        self.metadata.write_text(canonical(dict(self.note, version=2, grant="none")))
        opts = [self.source, *self.args, "--note", self.metadata]
        result = self.cli("explain-review", *opts)
        self.assertIn('"cause":{"kind":"access"}', result)
        self.assertEqual(
            self.cli("verify-cause", *opts, "--packet", "-", data=result.encode()), result
        )
        self.cli("verify-cause", *opts, "--packet", "-", data=self.wire.encode(), success=False)

    def test_pending_display_roundtrip_does_not_save_a_ticket(self):
        db = self.root / "desk.db"
        TrackedTurnStore.create(db)
        RunObserver(db).apply(self.feed, case_id="desk", expected=self.host["expected"])
        desk = ReviewDesk(db)
        note = self.note.copy()
        note.pop("seen")
        row = desk.prepare(self.feed, notes=[note], **self.host)[0]
        pending = dict(id=row["id"], ticket=row["ticket"])
        self.metadata.write_text(canonical(pending))
        opts = [self.source, *self.args, "--database", db, "--pending", self.metadata]
        wire = self.cli("explain-review", *opts)
        self.assertEqual(
            wire, canonical(desk.explain_pending(self.feed, **self.host, pending=pending)) + "\n"
        )
        self.assertEqual(self.cli("verify-cause", *opts, "--packet", "-", data=wire.encode()), wire)
        self.assertEqual(
            desk.confirm(case_id="desk", reviewer="mira", shown=[pending])[0]["outcome"], "saved"
        )
        self.cli("verify-cause", *opts, "--packet", "-", data=wire.encode(), success=False)
