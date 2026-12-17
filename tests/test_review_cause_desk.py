"""A display can change while its evidence is being checked."""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_updates_demo import _history, _notes
from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.recheck import _History
from premisewire.review_cause import explain_review
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


class PendingCause(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "check #.db"
        TrackedTurnStore.create(self.path)
        self.host = dict(case_id="desk", reviewer="mira")
        self.note = dict(_notes(_history())[0], version=1)
        self.desk = ReviewDesk(self.path)
        self.worker = ReviewDesk(self.path)
        self.feed = self.publish(3)
        self.pending = self.prepare(self.note)
        self.opts = dict(**self.host, expected=self.feed["digest"], pending=self.pending)

    def publish(self, n):
        feed = build_feed(case_id="desk", samples=_history()[:n])
        RunObserver(self.path).apply(feed, case_id="desk", expected=feed["digest"])
        return feed

    def prepare(self, note):
        row = self.worker.prepare(
            self.feed, expected=self.feed["digest"], **self.host, notes=[note]
        )[0]
        return dict(id=row["id"], ticket=row["ticket"])

    def confirm(self):
        return self.worker.confirm(**self.host, shown=[self.pending])[0]["outcome"]

    def test_same_projection_as_host_no_implicit_confirmation(self):
        host = dict(**self.host, expected=self.feed["digest"])
        result = self.desk.explain_pending(self.feed, **self.opts)
        self.assertEqual(result, explain_review(self.feed, **host, note=dict(self.note, seen=None)))
        wire = canonical(result)
        self.assertNotIn(self.pending["ticket"], wire)
        self.assertEqual(self.worker.verify_pending_cause(wire, self.feed, **self.opts), result)
        self.assertEqual(self.prepare(self.note), self.pending)
        self.assertEqual(self.confirm(), "saved")
        with self.assertRaises(WireError):
            self.desk.verify_pending_cause(wire, self.feed, **self.opts)
        with self.assertRaises(WireError):
            self.desk.explain_pending(self.feed, **self.opts)
        self.assertEqual(self.confirm(), "duplicate")

    def test_next_publication_starts_at_last_confirmed_display(self):
        old = canonical(self.desk.explain_pending(self.feed, **self.opts))
        self.confirm()
        self.feed = self.publish(5)
        options = dict(self.opts, expected=self.feed["digest"], pending=self.prepare(self.note))
        with self.assertRaises(WireError):
            self.worker.verify_pending_cause(old, self.feed, **options)
        result = self.desk.explain_pending(self.feed, **options)
        self.assertEqual(
            result["cause"],
            dict(kind="change", revision=4, fields={"status": ["refuted", "supported"]}),
        )

    def test_refuse_sibling_or_stale_ticket_before_history_io(self):
        for update in (
            dict(reviewer="dev"),
            dict(expected="0" * 64),
            dict(pending=None),
            dict(pending=dict(self.pending, extra=True)),
            dict(pending=dict(self.pending, id="other")),
            dict(pending=dict(self.pending, ticket="0" * 64)),
        ):
            with (
                self.assertRaises(WireError),
                patch.object(_History, "__init__", side_effect=AssertionError),
            ):
                self.desk.explain_pending(self.feed, **(self.opts | update))

    def test_reject_on_concurrent_confirmation(self):
        packet = canonical(self.desk.explain_pending(self.feed, **self.opts))

        def confirm_mid_read(history, *args):
            self.assertEqual(self.confirm(), "saved")
            return compare(history, *args)

        compare = _History.compare
        with (
            patch.object(_History, "compare", confirm_mid_read),
            self.assertRaisesRegex(WireError, "unconfirmed"),
        ):
            self.desk.verify_pending_cause(packet, self.feed, **self.opts)
        self.assertEqual(self.confirm(), "duplicate")

    def test_reject_if_head_advances_mid_read(self):
        def publish_mid_read(history, *args):
            self.publish(5)
            return compare(history, *args)

        compare = _History.compare
        with (
            patch.object(_History, "compare", publish_mid_read),
            self.assertRaisesRegex(WireError, "published"),
        ):
            self.desk.explain_pending(self.feed, **self.opts)

    def test_reject_concurrent_revocation_and_allow_withheld_notice(self):
        held = []

        def revoke_mid_read(history, *args):
            held.append(self.prepare(dict(self.note, version=2, grant="none")))
            return compare(history, *args)

        compare = _History.compare
        with (
            patch.object(_History, "compare", revoke_mid_read),
            self.assertRaisesRegex(WireError, "unconfirmed"),
        ):
            self.desk.explain_pending(self.feed, **self.opts)
        notice = self.desk.explain_pending(None, **dict(self.opts, pending=held[0]))
        self.assertEqual(notice["cause"], dict(kind="withheld"))
        with self.assertRaises(WireError):
            self.confirm()

    def test_reject_inconsistent_pending_position(self):
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE review_displays SET pending='{}'")
        db.close()
        with self.assertRaisesRegex(WireError, "checkpoint"):
            self.desk.explain_pending(self.feed, **self.opts)
