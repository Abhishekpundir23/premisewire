"""A trusted desk must check every row twice without holding a lock over feed I/O."""

import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_updates_demo import _history, _notes
from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.recheck import _History
from premisewire.review_cause import explain_reviews
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


class DeskQueues(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "queued #%.sqlite"
        TrackedTurnStore.create(self.path)
        self.desk = ReviewDesk(self.path)
        self.feed = self.publish(5)
        self.host = dict(case_id="desk", expected=self.feed["digest"])
        self.note = dict(_notes(_history())[0], version=1)
        self.pending = [self.prepare(person, self.note) for person in ["mira", "dev", "jo"]]
        self.rows = self.explain()
        self.wire = canonical(self.rows)

    def publish(self, revision):
        feed = build_feed(case_id="desk", samples=_history()[:revision])
        RunObserver(self.path).apply(feed, case_id="desk", expected=feed["digest"])
        return feed

    def prepare(self, reviewer, note):
        row = ReviewDesk(self.path).prepare(
            self.feed, **self.host, reviewer=reviewer, notes=[note]
        )[0]
        return dict(reviewer=reviewer, id=row["id"], ticket=row["ticket"])

    def explain(self):
        return self.desk.explain_pending_reviews(self.feed, **self.host, pending=self.pending)

    def verify(self):
        return ReviewDesk(self.path).verify_pending_causes(
            self.wire, self.feed, **self.host, pending=self.pending
        )

    def confirmed(self):
        db = sqlite3.connect(self.path)
        try:
            return set(
                r[0] for r in db.execute("select reviewer from review_displays where confirmed=1")
            )
        finally:
            db.close()

    def during_second(self, operation):
        compared = []
        original = _History.compare

        def inject(history, *args):
            compared.append(history)
            if len(compared) == 2:
                operation()
            return original(history, *args)

        return patch.object(_History, "compare", inject)

    def test_packets_are_portable_and_verification_never_acknowledges(self):
        reviews = [
            dict(reviewer=row["reviewer"], note=dict(self.note, seen=None)) for row in self.pending
        ]
        self.assertEqual(self.rows, explain_reviews(self.feed, **self.host, reviews=reviews))
        self.assertEqual(self.verify(), self.rows)
        self.assertEqual(self.confirmed(), set())
        for item, row in zip(self.pending, self.rows, strict=True):
            who = item["reviewer"]
            single = dict(id=item["id"], ticket=item["ticket"])
            checked = self.desk.verify_pending_cause(
                canonical(row), self.feed, **self.host, reviewer=who, pending=single
            )
            self.assertNotIn(single["ticket"], self.wire)
            self.assertEqual(checked, row)
        self.wire = canonical(self.rows[:-1])
        with self.assertRaises(WireError):
            self.verify()
        self.assertFalse(self.confirmed())

    def test_preflight_failure_on_last_ticket_never_opens_evidence(self):
        a, b, c = self.pending
        for invalid in (
            [],
            [a, b, c, c],
            [a, b, dict(c, ticket=a["ticket"])],
            [a, b, dict(c, extra=1)],
            [a, b, dict(c, reviewer="other")],
            [a, b, dict(c, ticket="a" * 64)],
            None,
            [a] * 257,
        ):
            with (
                self.assertRaises(WireError),
                patch.object(_History, "__init__", side_effect=AssertionError),
            ):
                self.desk.verify_pending_causes(self.wire, self.feed, **self.host, pending=invalid)

    def test_other_process_can_confirm_first_row_during_second_comparison(self):
        # A blocked writer here would demonstrate a lock across the caller's evidence read.
        def confirm():
            first = self.pending[0]
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "premisewire",
                    "observer",
                    "confirm-display",
                    self.path,
                    "--case",
                    "desk",
                    "--reviewer",
                    "mira",
                    "--shown",
                    "-",
                ],
                capture_output=True,
                timeout=15,
                text=True,
                input=canonical([dict(id=first["id"], ticket=first["ticket"])]),
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)

        with self.during_second(confirm), self.assertRaisesRegex(WireError, "unconfirmed"):
            self.verify()
        self.assertEqual(self.confirmed(), {"mira"})
        # Re-preparing an acknowledged row does not make it pending.
        self.assertEqual(self.prepare("mira", self.note), self.pending[0])
        with self.assertRaisesRegex(WireError, "unconfirmed"):
            self.explain()

    def test_revocation_during_read_rejects_even_with_identical_other_packets(self):
        fresh = []
        with (
            self.during_second(
                lambda: fresh.append(self.prepare("jo", dict(self.note, version=2, grant="none")))
            ),
            self.assertRaisesRegex(WireError, "unconfirmed"),
        ):
            self.verify()
        self.pending[-1] = fresh[0]
        with self.assertRaises(WireError):
            self.verify()
        latest = self.explain()
        self.assertEqual(latest[:-1], self.rows[:-1])
        self.assertEqual(latest[-1]["cause"], dict(kind="withheld"))
        self.wire = canonical(latest)
        self.assertEqual(self.verify(), latest)
        self.assertFalse(self.confirmed())

    def test_replace_note_instance_mid_sender(self):
        with (
            self.during_second(
                lambda: self.prepare("dev", dict(self.note, instance="next", version=2))
            ),
            self.assertRaisesRegex(WireError, "unconfirmed"),
        ):
            self.explain()

    def test_head_advances_during_read(self):
        with (
            self.during_second(lambda: self.publish(6)),
            self.assertRaisesRegex(WireError, "published"),
        ):
            self.verify()

    def test_unrelated_update_does_not_cancel_the_batch(self):
        with self.during_second(lambda: self.prepare("other", self.note)):
            self.assertEqual(self.verify(), self.rows)

    def test_freeze_ticket_list_before_reading_feed(self):
        with self.during_second(self.pending.clear):
            self.assertEqual(self.verify(), self.rows)

    def test_wholly_withheld_still_checks_publication(self):
        self.pending = [
            self.prepare(row["reviewer"], dict(self.note, version=2, grant="none"))
            for row in self.pending
        ]
        self.feed = None
        rows = self.explain()
        self.assertTrue(all(row["cause"] == dict(kind="withheld") for row in rows))
        self.wire = canonical(rows)
        self.assertEqual(self.verify(), rows)
        self.publish(6)
        with self.assertRaises(WireError):
            self.verify()
