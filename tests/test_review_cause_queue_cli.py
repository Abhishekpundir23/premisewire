"""The CLI emits one complete array, including for a pending SQLite queue."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_updates_demo import fixtures
from premisewire import canonical
from premisewire.observer import RunObserver
from premisewire.review_cause import explain_reviews
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


class QueueCommands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.feed, notes = fixtures()
        self.reviews = [
            dict(reviewer=f"r-{i}", note=dict(n, version=1)) for i, n in enumerate(notes)
        ]
        self.host = dict(case_id="desk", expected=self.feed["digest"])
        self.rows = explain_reviews(self.feed, **self.host, reviews=self.reviews)
        self.source = self.root / "run.json"
        self.records = self.root / "private.json"
        self.packets = self.root / "packets.json"
        for path, data in (
            (self.source, self.feed),
            (self.records, self.reviews),
            (self.packets, self.rows),
        ):
            path.write_text(canonical(data))
        self.args = ["--case", "desk", "--expected", self.feed["digest"]]
        self.opts = [self.source, *self.args, "--reviews", self.records]

    def cli(self, op, *args, stdin=b"", ok=True):
        proc = subprocess.run(
            [sys.executable, "-m", "premisewire", "observer", op, *args],
            input=stdin,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0 if ok else 2, proc.stderr)
        if ok:
            self.assertFalse(proc.stderr)
            return proc.stdout
        self.assertFalse(proc.stdout)
        self.assertNotIn(b"Traceback", proc.stderr)
        self.assertNotIn(self.rows[0]["context"].encode(), proc.stderr)

    def test_complete_array_and_each_stdin_source(self):
        expected = self.packets.read_bytes() + b"\n"
        self.assertEqual(self.cli("explain-reviews", *self.opts), expected)
        self.assertEqual(
            self.cli("verify-causes", *self.opts, "--packets", "-", stdin=expected), expected
        )
        self.assertEqual(
            self.cli(
                "verify-causes",
                "-",
                *self.args,
                "--reviews",
                self.records,
                "--packets",
                self.packets,
                stdin=self.source.read_bytes(),
            ),
            expected,
        )
        self.assertEqual(
            self.cli(
                "explain-reviews",
                self.source,
                *self.args,
                "--reviews",
                "-",
                stdin=self.records.read_bytes(),
            ),
            expected,
        )

    def test_late_mismatch_has_no_partial_stdout(self):
        for data in (
            canonical(self.rows[:-1]).encode(),
            canonical(self.rows[:-1] + [self.rows[0]]).encode(),
            self.packets.read_bytes() + b"\r\n",
            b" " * (256 * 1024 + 1),
        ):
            self.cli("verify-causes", *self.opts, "--packets", "-", stdin=data, ok=False)

    def test_wholly_withheld_does_not_open_missing_feed(self):
        self.source.unlink()
        for record in self.reviews:
            record["note"].update(grant="none", version=2)
        self.records.write_text(canonical(self.reviews))
        rows = self.cli("explain-reviews", *self.opts)
        self.assertEqual(rows.count(b'"kind":"access"'), 3)
        self.assertEqual(self.cli("verify-causes", *self.opts, "--packets", "-", stdin=rows), rows)
        self.cli("verify-causes", *self.opts, "--packets", self.packets, ok=False)

    def test_reject_duplicate_flags_ambiguous_sources_and_nonarrays(self):
        for extra in (
            ["--reviews", self.records],
            ["--reviewer", "other"],
            ["--database", "unused"],
            ["--pending", self.records],
        ):
            self.cli("explain-reviews", *self.opts, *extra, ok=False)
        self.cli("verify-causes", *self.opts, "--packets", "-", "--packets", self.packets, ok=False)
        self.cli(
            "verify-causes", "-", *self.args, "--reviews", self.records, "--packets", "-", ok=False
        )
        self.cli("explain-reviews", self.source, *self.args, "--pending", self.records, ok=False)
        self.cli(
            "explain-reviews",
            self.source,
            *self.args,
            "--reviews",
            "-",
            stdin=canonical(self.reviews[0]).encode(),
            ok=False,
        )

    def test_pending_triples_share_one_snapshot_and_require_current_records(self):
        path = self.root / "check %.db"
        TrackedTurnStore.create(path)
        RunObserver(path).apply(self.feed, **self.host)
        desk = ReviewDesk(path)
        pending = []
        for review in self.reviews:
            who = review["reviewer"]
            note = review["note"].copy()
            note.pop("seen")
            item = desk.prepare(self.feed, **self.host, reviewer=who, notes=[note])[0]
            pending.append(dict(reviewer=who, id=item["id"], ticket=item["ticket"]))
        self.records.write_text(canonical(pending))
        opts = [self.source, *self.args, "--database", path, "--pending", self.records]
        wire = self.cli("explain-reviews", *opts)
        self.assertEqual(
            wire,
            (
                canonical(desk.explain_pending_reviews(self.feed, **self.host, pending=pending))
                + "\n"
            ).encode(),
        )
        self.assertEqual(self.cli("verify-causes", *opts, "--packets", "-", stdin=wire), wire)
        last = pending[-1].copy()
        self.assertEqual(
            desk.confirm(case_id="desk", reviewer=last.pop("reviewer"), shown=[last])[0]["outcome"],
            "saved",
        )
        self.cli("verify-causes", *opts, "--packets", "-", stdin=wire, ok=False)
