"""Bind one explicit edit to a saved review, live grants and exact journal pins."""

import sqlite3
import unittest
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from examples.correction_choices_demo import REQUEST, THREAD
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet, prepare, receive


class CorrectionEditTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        policy, events = pw.parse(THREAD)
        self.replica = pw.Replica(self.root / "writer.db", policy)
        for row in events:
            self.replica.record(row.agent, row.kind, row.value, row.evidence)
        self.before = self.replica.journal("desk")
        self.desk = Reader()
        self.queue = self.review("review.db")
        self.review_id = pw.correction_queue_id(self.queue)
        self.edit = pw.CorrectionEdit(
            conversation="map-a",
            sequence=1,
            stage="expanded",
            writer="qa",
            target="qa:4",
            request=REQUEST,
            replacement="east.midnight",
            evidence="Checked the final East export.",
        )
        self.args = dict(
            replica=self.replica,
            queue=self.queue,
            edit=self.edit,
            receiver="desk",
            permission=self.permission,
            latest=self.desk.latest,
        )
        self.proposal = pw.preview_correction(**self.args)
        self.data = encode(self.proposal)

    def review(self, name):
        queue = pw.CorrectionQueue.create(self.root / name)
        packet = prepare(queue, self.desk, "map-a", "qa:4")
        receive(queue, self.desk, packet, "map-a", "expanded", "qa:4")
        return queue

    def permission(self):
        return dict(
            pin=self.replica.journal("desk").pin,
            writer="qa",
            generation=1,
            scope="correction-write",
        )

    def confirm(self, **changes):
        return pw.confirm_correction(**(dict(self.args, data=self.data, approved=True) | changes))

    def reject(self, **changes):
        self.assertRaises(pw.WireError, pw.preview_correction, **(self.args | changes))
        self.assertRaises(pw.WireError, self.confirm, **changes)

    def short_review(self, selection):
        queue = pw.CorrectionQueue.create(self.root / "short.db")
        desk = self.desk
        access = dict(view="short", **desk.access)
        menu = encode(pw.correction_choices(desk.current, REQUEST, **access))
        queue.register("map-a", menu, desk.current, REQUEST, **access)
        reply = pw.answer_correction_choices(menu, desk.current, REQUEST, selection, **access)
        receive(queue, desk, packet(encode(reply), "map-a", "short"), "map-a", "short", selection)
        return dict(queue=queue, edit=replace(self.edit, stage="short"))

    def test_short_menu_selection_can_authorize_one_approved_change(self):
        review = self.short_review("qa:4")
        proposed = pw.preview_correction(**(self.args | review))
        data = encode(proposed)
        self.assertEqual(self.confirm(data=data, **review)["outcome"], "recorded")
        self.assertEqual(self.confirm(data=data, **review)["outcome"], "duplicate")
        after = self.replica.journal("desk")
        self.assertEqual(after.pin, proposed["after"])
        self.assertEqual(len(after.boundaries), len(self.before.boundaries) + 1)
        self.assertEqual(len(after.events), len(self.before.events) + 2)

    def test_none_of_these_cannot_be_upgraded_to_a_selection(self):
        self.reject(**self.short_review(None))
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_requires_concrete_stores_and_valid_receiver(self):
        self.assertRaises(pw.WireError, pw.correction_queue_id, self.replica)
        self.reject(replica=self.queue)
        self.reject(queue=self.replica)
        self.reject(receiver="Desk")
        self.reject(receiver="other")
        self.reject(edit=asdict(self.edit))
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_rejects_mismatched_or_invalid_intent_without_revealing_text(self):
        for text in (self.edit.evidence, self.edit.request):
            self.assertNotIn(text, repr(self.edit))
            self.assertNotIn(text.encode(), self.data)
        fields = dict(
            conversation=["unknown", "A", None],
            sequence=[0, True, 1.0, 2, 2**53],
            stage=["short", "all", "unknown"],
            writer=["ops", "QA", None],
            target=[None, "all", "ops:1", "qa:04", "qa:5"],
            replacement=["!east.midnight", "west.midnight", True, ""],
            request=["", REQUEST + " Again.", None],
            evidence=[1, " ", "\n", "x" * 513],
        )
        for name, values in fields.items():
            for value in values:
                with self.subTest(field=name, value=value):
                    self.reject(edit=replace(self.edit, **{name: value}))
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_requires_explicit_approval_of_the_exact_canonical_preview(self):
        self.assertRaises(TypeError, pw.confirm_correction, **self.args, data=self.data)
        for bad in (None, False, 1, "yes", object()):
            self.assertRaises(pw.WireError, self.confirm, approved=bad)
        for bad in (
            None,
            self.proposal,
            bytearray(self.data),
            b"",
            b"x" * 1025,
            self.data + b" ",
            encode(dict(self.proposal, status="unknown")),
        ):
            self.assertRaises(pw.WireError, self.confirm, data=bad)
        for fields in (dict(evidence="Different log."), dict(replacement=None)):
            self.assertRaises(pw.WireError, self.confirm, edit=replace(self.edit, **fields))
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_equal_review_entries_in_another_queue_cannot_reuse_the_preview(self):
        other = self.review("other.db")
        self.assertEqual(other.entries(), self.queue.entries())
        other_id = pw.correction_queue_id(other)
        self.assertNotEqual(other_id, self.review_id)
        other_preview = pw.preview_correction(**(self.args | dict(queue=other)))
        self.assertNotEqual(other_preview["context"], self.proposal["context"])
        self.assertRaises(pw.WireError, self.confirm, queue=other)
        self.assertRaises(pw.WireError, self.confirm, data=encode(other_preview))
        self.assertEqual(self.confirm()["outcome"], "recorded")

    def test_grant_reader_cannot_switch_review_queues_during_confirmation(self):
        other = self.review("other.db")
        original = self.queue.path
        calls = 0

        def switch():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.queue.path = other.path
            return self.permission()

        self.assertRaises(pw.WireError, self.confirm, permission=switch)
        self.assertEqual(self.queue.path, other.path)
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)
        self.queue.path = original
        self.assertEqual(self.confirm()["outcome"], "recorded")

    def test_old_menu_cannot_authorize_a_new_journal_or_renewed_display(self):
        self.desk.generation += 1
        self.reject()
        self.desk.generation -= 1
        self.replica.record("qa", "assert", "east.dawn", "Dawn passed a second check.")
        self.desk.current = self.replica.journal("desk")
        self.reject()
        self.assertEqual(self.replica.journal("desk").pin, self.desk.current.pin)

    def test_display_and_write_permissions_are_not_interchangeable(self):
        self.reject(latest=self.permission)
        self.reject(permission=self.desk.latest)
        self.reject(permission=Mock(side_effect=RuntimeError("private")))
        for fields in (
            dict(writer="ops"),
            dict(pin="0" * 64),
            dict(scope="other"),
            dict(extra=True),
            dict(generation=True),
            dict(generation=0),
            dict(generation=2**31),
        ):
            self.reject(permission=Mock(return_value=self.permission() | fields))
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_changed_permission_after_provisional_write_rolls_back_and_allows_retry(self):
        grant = self.permission()
        for final in (None, dict(grant, generation=2)):
            for operation in (pw.preview_correction, pw.confirm_correction):
                reader = Mock(side_effect=[grant, final])
                opts = self.args | dict(permission=reader)
                if operation is pw.confirm_correction:
                    opts.update(approved=True, data=self.data)
                self.assertRaises(pw.WireError, operation, **opts)
                self.assertEqual(reader.call_count, 2)
                self.assertEqual(self.replica.journal("desk").pin, self.before.pin)
        self.assertEqual(self.confirm()["outcome"], "recorded")

    def test_changed_stage_or_damaged_menu_stops_confirmation(self):
        with closing(sqlite3.connect(self.queue.path)) as db:
            with db:
                db.execute("UPDATE decisions SET stage='short'")
            self.reject()
            self.reject(edit=replace(self.edit, stage="short"))
            with db:
                db.execute("UPDATE decisions SET stage='expanded'")
                db.execute("UPDATE conversations SET menu=?", (b"{}",))
            self.reject()
        self.assertEqual(self.replica.journal("desk").pin, self.before.pin)

    def test_retry_rechecks_original_binding_even_for_invalid_sqlite_types(self):
        self.confirm()
        with closing(sqlite3.connect(self.queue.path)) as db:
            for bad in (b"{}", "unexpected text", 123):
                with db:
                    db.execute("UPDATE conversations SET menu=?", (bad,))
                self.assertRaises(pw.WireError, self.confirm)
        self.assertEqual(self.replica.journal("desk").pin, self.proposal["after"])

    def test_independent_verifier_requires_exact_transition_and_host_inputs(self):
        self.confirm()
        after = self.replica.journal("desk")
        options = dict(
            data=self.data,
            before=self.before,
            after=after,
            edit=self.edit,
            review_id=self.review_id,
            generation=1,
        )
        self.assertEqual(pw.verify_correction_change(**options), self.proposal)
        boundaries = self.before.boundaries + [
            dict(kind="commit", events=[e.id]) for e in after.events[-2:]
        ]
        split = pw.Journal(self.replica.policy, "desk", after.events, boundaries=boundaries)
        self.assertEqual(split.snapshot, after.snapshot)
        self.assertNotEqual(split.pin, after.pin)
        for bad in (
            dict(before=after),
            dict(after=self.before),
            dict(after=split),
            dict(before=None),
            dict(after=self.replica),
            dict(generation=True),
            dict(generation=2),
            dict(review_id="x"),
            dict(review_id="0" * 32),
            dict(data=self.data + b"\n"),
            dict(data=self.proposal),
            dict(edit=replace(self.edit, request="Another request.")),
        ):
            with self.subTest(field=list(bad)):
                self.assertRaises(pw.WireError, pw.verify_correction_change, **(options | bad))
