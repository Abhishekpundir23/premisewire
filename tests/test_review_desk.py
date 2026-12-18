"""Prepare and acknowledge independently confirmed rows in an existing observed store."""

import copy
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from examples.review_updates_demo import _history, _notes
from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


def shown(rows):
    return [dict(id=r["id"], ticket=r["ticket"]) for r in rows]


def labels(rows):
    return [row["attention"] for row in rows]


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "queue #.db"
        TrackedTurnStore.create(self.path)
        self.observer = RunObserver(self.path)
        self.desk = ReviewDesk(self.path)
        self.samples = _history()
        self.notes = [n | dict(version=1) for n in _notes(self.samples)]
        self.feed = self.publish(2)
        self.host = dict(case_id="desk", reviewer="mira")

    def publish(self, n, case="desk"):
        packet = build_feed(case_id=case, samples=self.samples[:n])
        self.observer.apply(packet, case_id=case, expected=packet["digest"])
        return packet

    def prepare(self, notes=None, packet=None, **host):
        packet = packet or self.feed
        return self.desk.prepare(
            packet,
            **(self.host | host),
            expected=packet["digest"],
            notes=self.notes if notes is None else notes,
        )

    def confirm(self, rows, **host):
        return ReviewDesk(self.path).confirm(**(self.host | host), shown=shown(rows))

    def test_prepare_is_not_a_display_and_retry_survives_restart(self):
        head = self.observer.head(case_id="desk")
        rows = self.prepare()
        self.assertEqual(rows, self.prepare())
        self.assertEqual(labels(rows), ["new"] * 3)
        self.assertEqual(len({r["ticket"] for r in rows}), 3)
        for row in rows:
            self.assertEqual(set(row), {"id", "action", "reason", "changed", "attention", "ticket"})
            self.assertRegex(row["ticket"], "^[0-9a-f]{64}$")
        self.assertEqual(self.confirm(rows[1:2]), [dict(id="receipt", outcome="saved")])
        self.assertEqual(labels(self.prepare()), ["new", "open", "new"])
        self.assertEqual(
            self.confirm(rows[1:]),
            [dict(id="receipt", outcome="duplicate"), dict(id="handoff", outcome="saved")],
        )
        self.assertEqual(shown(rows), shown(self.prepare()))
        self.assertEqual(self.observer.head(case_id="desk"), head)

    def test_same_ids_in_different_reviewers_and_cases_are_independent(self):
        rows = self.prepare()
        other = self.prepare(reviewer="dev")
        packet = self.publish(2, "other")
        notes = [
            n
            | dict(
                opening=n["opening"] | dict(case="other", digest=self.publish(1, "other")["digest"])
            )
            for n in self.notes
        ]
        second = self.prepare(notes, packet, case_id="other")
        with self.assertRaises(WireError):
            self.confirm(rows, reviewer="dev")
        with self.assertRaises(WireError):
            self.confirm(rows, case_id="other")
        self.confirm(rows)
        self.assertEqual(self.prepare(reviewer="dev"), other)
        self.assertEqual(self.prepare(notes, packet, case_id="other"), second)

    def test_observer_advance_invalidates_even_an_unreplaced_ticket(self):
        rows = self.prepare()
        self.confirm(rows[:1])
        latest = self.publish(3)
        for batch in [rows[:1], rows[1:]]:
            with self.assertRaises(WireError):
                self.confirm(batch)
        with self.assertRaises(WireError):
            self.prepare()
        new = self.prepare(packet=latest)
        self.assertEqual(labels(new), ["open", "new", "new"])
        self.assertNotEqual(shown(new), shown(rows))
        with self.assertRaises(WireError):
            self.confirm(rows[1:])
        self.confirm(new)
        self.assertEqual(labels(self.prepare(packet=self.publish(5))), ["new", "open", "new"])

    def test_stale_access_cannot_open_the_feed_or_confirm_an_earlier_ticket(self):
        rows = self.prepare()
        held = [n | dict(grant="none", version=2) for n in self.notes]
        load = Mock(side_effect=AssertionError("unexpected read"))
        opts = self.host | dict(expected=self.feed["digest"])
        denied = self.desk._prepare(load, notes=held, **opts)
        self.assertTrue(all(r["action"] == "deny" and not r["changed"] for r in denied))
        with self.assertRaises(WireError):
            self.confirm(rows)
        with self.assertRaises(WireError):
            self.desk._prepare(load, notes=self.notes, **opts)
        self.confirm(denied)
        self.assertEqual(labels(self.desk._prepare(load, notes=held, **opts)), ["open"] * 3)
        restored = self.prepare([n | dict(version=3) for n in self.notes])
        self.assertEqual(labels(restored), ["new"] * 3)
        self.assertNotEqual(shown(restored), shown(rows))
        with self.assertRaises(WireError):
            self.confirm(denied)
        load.assert_not_called()

    def test_publication_and_permission_races_are_rechecked_after_the_read(self):
        before = self.prepare()
        opts = self.host | dict(notes=self.notes, expected=self.feed["digest"])

        def withdraw():
            self.prepare([self.notes[1] | dict(version=2, grant="none")])
            return self.feed

        with self.assertRaisesRegex(WireError, "version"):
            self.desk._prepare(withdraw, **opts)
        self.assertEqual(self.prepare(self.notes[:1]), before[:1])
        self.confirm(before[:1])
        with self.assertRaises(WireError):
            self.confirm(before[1:])

        def advance():
            self.publish(3)
            return self.feed

        with self.assertRaisesRegex(WireError, "current published"):
            self.desk._prepare(advance, **(opts | dict(notes=self.notes[:1])))

    def test_replacement_needs_new_instance_and_version_even_with_reused_id(self):
        brief = self.notes[0]
        self.confirm(self.prepare([brief]))
        for conflict in [
            dict(grant="none"),
            dict(instance="other"),
            dict(version=2, select="both", confirmed="both", grant="both"),
        ]:
            with self.assertRaises(WireError):
                self.prepare([brief | conflict])
        old = self.prepare([brief])
        self.assertEqual(labels(old), ["open"])
        replacement = brief | dict(instance="second", version=2)
        new = self.prepare([replacement])
        self.assertEqual(labels(new), ["new"])
        with self.assertRaises(WireError):
            self.confirm(old)
        with self.assertRaises(WireError):
            self.prepare([brief])
        self.assertEqual(self.prepare([replacement]), new)

    def test_late_error_rolls_back_both_preparation_and_confirmation(self):
        rows = self.prepare()
        broken = self.notes[-1] | dict(version=2, instance="other", baseline="0" * 64)
        with self.assertRaises(WireError):
            self.prepare([self.notes[0] | dict(version=2), broken])
        self.assertEqual(self.prepare(), rows)
        with self.assertRaises(WireError):
            self.confirm([*rows[:2], rows[-1] | dict(ticket=rows[0]["ticket"])])
        self.assertEqual(self.prepare(), rows)
        self.assertEqual([r["outcome"] for r in self.confirm(rows)], ["saved"] * 3)

    def test_snapshot_is_frozen_before_external_io(self):
        notes = copy.deepcopy(self.notes)

        def mutate():
            notes[1]["opening"]["revision"] = 5
            notes[0]["grant"] = "none"
            notes.reverse()
            return self.feed

        load = Mock(side_effect=mutate)
        result = self.desk._prepare(load, notes=notes, expected=self.feed["digest"], **self.host)
        self.assertEqual(result, self.prepare())
        load.assert_called_once_with()

    def test_invalid_notes_and_invalid_confirmation_sets_are_rejected(self):
        load = Mock(side_effect=AssertionError("unexpected feed read"))
        first = self.notes[0]
        bad = [
            [],
            None,
            [first, first],
            self.notes * 86,
            [first | dict(extra=0)],
            [first | dict(seen=None)],
        ]
        for name, values in {
            "version": [None, True, 0, -1, 1.0, 2**53],
            "instance": [None, "", "Bad", True],
            "id": ["a\n", "", 1],
            "grant": ["bad", False],
            "confirmed": [0],
            "opening": [{}],
        }.items():
            bad.extend([[first | {name: v}] for v in values])
        for notes in bad:
            with self.subTest(notes=str(notes)[:65]), self.assertRaises(WireError):
                self.desk._prepare(load, notes=notes, expected=self.feed["digest"], **self.host)
        load.assert_not_called()
        rows = self.prepare()
        one = shown(rows)[0]
        for items in [
            None,
            {},
            [],
            [one] * 2,
            [one] * 257,
            [one | dict(extra=1)],
            [one | dict(id="")],
            [rows[0]],
            [one | dict(ticket=None)],
            [one | dict(ticket="A" * 64)],
        ]:
            with self.assertRaises(WireError):
                self.desk.confirm(shown=items, **self.host)
        self.assertEqual(self.prepare(), rows)

    def test_invalid_publication_and_uninitialized_files_fail_closed(self):
        for path in [self.path.with_name("missing"), self.path.with_name("empty")]:
            if path.name == "empty":
                TrackedTurnStore.create(path)
            with self.assertRaises(WireError):
                ReviewDesk(path).prepare(
                    self.feed, notes=self.notes, expected=self.feed["digest"], **self.host
                )
            self.assertEqual(path.exists(), path.name == "empty")
        rows = self.prepare()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE heads SET revision=revision+1 WHERE case_id='desk'")
        with self.assertRaises(WireError):
            self.prepare()
        with self.assertRaises(WireError):
            self.confirm(rows)

    def test_full_queue_verifies_once_and_retains_no_raw_capture(self):
        notes = [self.notes[0] | dict(id=f"i-{n}") for n in range(256)]
        from premisewire.observer import _checked

        with patch("premisewire.recheck._checked", wraps=_checked) as verify:
            rows = self.prepare(notes)
            verify.assert_called_once()
        self.confirm(rows[::2])
        before = self.prepare(notes)
        self.assertEqual(labels(before), ["open", "new"] * 128)
        with closing(sqlite3.connect(self.path)) as db:
            data = canonical(db.execute("SELECT * FROM review_displays").fetchall())
        self.assertNotIn(self.samples[0]["sha"], data)
        self.assertNotIn("jobs", data)
