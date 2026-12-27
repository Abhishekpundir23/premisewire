"""Read-first retries under real SQLite locks and controlled changes between transactions."""

import json
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import premisewire as pw
from examples.correction_choices_demo import REQUEST, journal
from examples.correction_expansion_demo import Reader, encode


class ReadFirstTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "review.db"
        self.queue = pw.CorrectionQueue.create(self.path)
        self.host = Reader()
        self.inputs = self.host.current, REQUEST
        self.access = self.host.access
        self.menus = {
            view: encode(pw.correction_choices(*self.inputs, view=view, **self.access))
            for view in ("short", "all")
        }
        self.register(self.queue, "east")

    def register(self, queue, name, view="short"):
        queue.register(name, self.menus[view], *self.inputs, view=view, **self.access)

    def action(self, choice, name="east", stage="short"):
        if stage == "expanded":
            menu = self.menus["short"]
            more = pw.answer_correction_choices(
                menu, *self.inputs, "all", view="short", **self.access
            )
            opening = menu, encode(more), *self.inputs
            display = encode(pw.expand_correction_choices(*opening, **self.access))
            reply = pw.answer_expanded_choices(display, *opening, choice, **self.access)
        else:
            reply = pw.answer_correction_choices(
                self.menus[stage], *self.inputs, choice, view=stage, **self.access
            )
        route = dict(conversation=name, stage=stage)
        data = encode(pw.correction_submission(encode(reply), **route))
        return dict(
            submission_bytes=data,
            journal=self.host.current,
            request=REQUEST,
            selection=choice,
            **route,
            **self.access,
        )

    def check_receipt(self, queue, action, outcome, sequence):
        route = dict(conversation=action["conversation"], stage=action["stage"])
        expected = dict(**route, outcome=outcome, sequence=sequence)
        self.assertEqual(pw.submit_read_first(queue, **action), expected)

    def test_reopened_duplicates_need_no_writer_even_after_a_final_choice(self):
        self.register(self.queue, "full", "all")
        self.register(self.queue, "more")
        actions = [
            (self.action("qa:4"), "recorded", 1),
            (self.action(None, "full", "all"), "recorded", 2),
            (self.action("all", "more"), "expanded", None),
            (self.action("qa:2", "more", "expanded"), "recorded", 3),
        ]
        for action, outcome, seq in actions:
            self.check_receipt(self.queue, action, outcome, seq)

        before = self.queue.entries()
        other = pw.CorrectionQueue(self.path)
        transaction = other._transaction

        @contextmanager
        def read_only(*, write=False):
            self.assertFalse(write)
            with transaction() as db:
                yield db
                self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
                self.assertEqual(db.total_changes, 0)

        # Hold a reserved writer lock on another connection. No sleeps or timing thresholds.
        with self.queue._transaction(write=True), patch.object(other, "_transaction", read_only):
            for action, _, seq in actions:
                self.check_receipt(other, action, "duplicate", seq)
        self.assertEqual(self.queue.entries(), before)

    def test_duplicate_rechecks_grant_and_journal_including_delayed_show_all(self):
        self.register(self.queue, "more")
        self.register(self.queue, "full", "all")
        grant = self.host.latest()
        changed = journal(withdrawn=True)
        actions = [
            self.action(None),
            self.action("qa:2", "full", "all"),
            self.action("all", "more"),
            self.action("qa:2", "more", "expanded"),
        ]
        for action in actions:
            self.queue.submit(**action)
        before = self.queue.entries()
        for action in actions:
            for change in [
                dict(latest=lambda: None),
                dict(latest=lambda: dict(grant, generation=2)),
                dict(latest=Mock(side_effect=[grant, dict(grant, generation=2)])),
                dict(journal=changed, latest=lambda: dict(grant, pin=changed.pin)),
                dict(request=REQUEST + " "),
            ]:
                self.assertRaises(
                    pw.WireError, pw.submit_read_first, self.queue, **(action | change)
                )
        self.assertEqual(self.queue.entries(), before)

    def test_matching_selection_alone_cannot_confirm_a_retry(self):
        action = self.action("qa:4")
        self.register(self.queue, "west")
        self.queue.submit(**action)
        self.queue.submit(**self.action("qa:4", "west"))
        before = self.queue.entries()
        changed = json.loads(action["submission_bytes"])
        changed["reply"]["menu"] = "ff" * 32
        for other in [
            dict(action, submission_bytes=encode(changed)),
            dict(action, writer="ops"),
            dict(action, conversation="west"),
            dict(action, stage="all"),
            dict(action, selection=None),
            dict(action, selection=False),
            dict(action, submission_bytes=self.action(None)["submission_bytes"]),
            dict(action, submission_bytes=action["submission_bytes"] + b" "),
            self.action("qa:5"),
            self.action("all"),
            self.action("qa:4", stage="all"),
        ]:
            self.assertRaises(pw.WireError, pw.submit_read_first, self.queue, **other)
        self.assertEqual(self.queue.entries(), before)

    def test_replaced_database_with_identical_action_cannot_acknowledge(self):
        action = self.action("qa:4")
        self.queue.submit(**action)
        self.path.rename(self.path.with_suffix(".old"))
        replacement = pw.CorrectionQueue.create(self.path)
        self.register(replacement, "east")
        replacement.submit(**action)
        self.assertRaises(pw.WireError, pw.submit_read_first, self.queue, **action)

    @contextmanager
    def handoff(self, intervene):
        transaction = self.queue._transaction
        modes = []

        @contextmanager
        def boundary(*, write=False):
            modes.append(write)
            with transaction(write=write) as db:
                yield db
            if not write:
                intervene()

        with patch.object(self.queue, "_transaction", boundary):
            yield
        self.assertEqual(modes, [False, True])

    def test_racing_commit_can_turn_a_miss_into_a_duplicate(self):
        peer = pw.CorrectionQueue(self.path)
        action = self.action("qa:4")
        with self.handoff(lambda: peer.submit(**action)):
            self.check_receipt(self.queue, action, "duplicate", 1)
        self.assertEqual(len(peer.entries()), 1)

    def test_racing_expansion_invalidates_the_short_answer(self):
        peer = pw.CorrectionQueue(self.path)
        with self.handoff(lambda: peer.submit(**self.action("all"))):
            self.assertRaises(pw.WireError, pw.submit_read_first, self.queue, **self.action("qa:4"))
        self.assertEqual(peer.status("east"), dict(stage="expanded", sequence=None))
        self.assertEqual(peer.entries(), [])

    def test_renewal_after_read_miss_prevents_write(self):
        action = self.action("qa:4")
        with self.handoff(lambda: setattr(self.host, "generation", 2)):
            self.assertRaises(pw.WireError, pw.submit_read_first, self.queue, **action)
        self.assertEqual(self.queue.entries(), [])
