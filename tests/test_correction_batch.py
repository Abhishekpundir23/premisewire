"""Exercise grouped saves and exact retention checks on a real SQLite outbox."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


class CorrectionBatchTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "outbox.db"
        self.queue = pw.CorrectionQueue.create(root / "review.db")
        self.authorize = Mock(return_value=True)
        self.a = pw.OutboxEntry(
            prepare(self.queue, Reader(), "one", "qa:4"), caller="qa", action="pick"
        )
        self.b = pw.OutboxEntry(
            prepare(self.queue, Reader(), "two", None), caller="ops", action="pick"
        )
        self.c = replace(self.a, action="other")

    def create(self, capacity=64):
        return self.enterContext(
            pw.CorrectionOutbox.create(self.path, self.authorize, capacity=capacity)
        )

    def reject(self, box, entries):
        for operation in (pw.enqueue_corrections, pw.retained_corrections):
            self.assertRaises(pw.WireError, operation, box, entries)

    def test_records_are_frozen_and_hide_the_packet(self):
        self.assertNotIn(self.a.packet.decode(), repr(self.a))
        self.assertFalse(hasattr(self.a, "__dict__"))
        with self.assertRaises(FrozenInstanceError):
            self.a.action = "changed"
        self.assertRaises(TypeError, pw.OutboxEntry, self.a.packet, "qa", "pick")

    def test_only_bounded_groups_of_concrete_entries(self):
        class Derived(pw.OutboxEntry):
            pass

        class CustomList(list):
            pass

        box = self.create(capacity=65)
        many = [replace(self.a, action=f"pick{i}") for i in range(65)]
        derived = Derived(self.b.packet, caller=self.b.caller, action=self.b.action)
        for bad in (
            [],
            (),
            self.a,
            iter(many[:1]),
            CustomList([self.a]),
            [self.a, derived],
            [None],
            many,
        ):
            self.reject(box, bad)
        self.assertEqual(box.pending, 0)
        self.assertIs(pw.enqueue_corrections(box, many[:64]), True)
        self.assertEqual(pw.retained_corrections(box, many[:64]), box.items())
        self.assertEqual(box.pending, 64)
        self.authorize.assert_not_called()

    def test_one_commit_preserves_insertion_order_and_lookup_uses_requested_order(self):
        box = self.create()
        entries = [self.b, self.a, self.c]
        self.assertIsNone(pw.retained_corrections(box, entries))
        commits = []
        box._db.set_trace_callback(lambda sql: commits.append(1) if sql == "COMMIT" else None)
        self.assertIs(pw.enqueue_corrections(box, entries), True)
        box._db.set_trace_callback(None)
        self.assertEqual(len(commits), 1)
        expected = tuple(pw.CorrectionDelivery(e.caller, e.action, "ready") for e in entries)
        entries.clear()
        self.assertEqual(box.items(), expected)
        box.close()
        with pw.CorrectionOutbox(self.path, self.authorize) as reopened:
            self.assertEqual(
                pw.retained_corrections(reopened, (self.c, self.a, self.b)), expected[::-1]
            )
            self.assertEqual(reopened.items(), expected)
            self.assertEqual(reopened._db.total_changes, 0)
        self.authorize.assert_not_called()

    def test_temporary_shortage_never_saves_a_prefix_or_hides_invalid_input(self):
        box = self.create(capacity=2)
        self.reject(box, (self.a, self.b, self.c))
        self.assertTrue(box.enqueue(self.c.packet, caller=self.c.caller, action=self.c.action))
        self.assertIs(pw.enqueue_corrections(box, [self.a, self.b]), False)
        self.assertIsNone(pw.retained_corrections(box, [self.a, self.b]))
        self.assertIs(pw.enqueue_corrections(box, (self.b,)), True)
        before = box.items()
        self.assertIs(pw.enqueue_corrections(box, [self.a]), False)
        fresh = replace(self.b, action="fresh")
        for bad in (
            self.a,
            replace(self.a, packet=self.b.packet),
            replace(self.b, action=""),
            replace(self.b, caller="QA"),
            replace(self.b, action=None),
            replace(fresh, packet=b"{}"),
            replace(fresh, packet=bytearray(self.b.packet)),
            replace(fresh, packet=self.b.packet + b" "),
        ):
            self.reject(box, [self.a, bad])
        self.assertRaises(pw.WireError, pw.enqueue_corrections, box, [self.a, self.b])
        self.assertEqual(box.items(), before)
        self.authorize.assert_not_called()

    def test_invalid_later_packet_leaves_the_entire_group_unsaved(self):
        box = self.create()
        before = box.items()
        self.reject(box, [self.a, replace(self.b, packet=b"{}"), self.c])
        self.reject(box, [self.a, self.b, self.a])
        self.assertEqual(box.items(), before)
        self.authorize.assert_not_called()

    def test_partial_or_mismatched_retention_requires_reconciliation(self):
        box = self.create()
        self.assertTrue(pw.enqueue_corrections(box, [self.a]))
        before = box.items()
        for mixed in ([self.a, self.b], [self.b, self.a], [replace(self.a, packet=self.b.packet)]):
            self.reject(box, mixed)
        self.assertEqual(pw.retained_corrections(box, [self.a]), before)
        self.assertIsNone(pw.retained_corrections(box, [self.b]))
        self.assertEqual(box.items(), before)

    def test_failed_or_skipped_insert_rolls_back_earlier_rows(self):
        box = self.create()
        self.assertTrue(pw.enqueue_corrections(box, [self.c]))
        before = box.items()
        for failure in ("ABORT, 'test failure'", "IGNORE"):
            with self.subTest(failure=failure):
                box._db.execute(f"""CREATE TEMP TRIGGER fail BEFORE INSERT ON outbox
                    WHEN NEW.caller='ops' BEGIN SELECT RAISE({failure}); END""")
                try:
                    self.assertRaises(pw.WireError, pw.enqueue_corrections, box, [self.a, self.b])
                finally:
                    box._db.execute("DROP TRIGGER fail")
                self.assertFalse(box._db.in_transaction)
                self.assertEqual(box.items(), before)
                self.assertIsNone(pw.retained_corrections(box, [self.a, self.b]))
        self.assertTrue(pw.enqueue_corrections(box, [self.a, self.b]))
        self.assertEqual(box.pending, 3)

    def test_lookup_reports_live_tickets_and_never_rearms_held_work(self):
        box = self.create()
        self.authorize.side_effect = [True, False]
        group = [self.a, self.b]
        self.assertTrue(pw.enqueue_corrections(box, group))
        with pw.CorrectionReceiver(self.queue, lambda *_: None) as receiver:
            box.pump(receiver)
        for status in ("pending", "uncertain"):
            expected = (
                pw.CorrectionDelivery("qa", "pick", status),
                pw.CorrectionDelivery("ops", "pick", "denied"),
            )
            self.assertEqual(pw.retained_corrections(box, group), expected)
            for item in group:
                self.assertRaises(pw.WireError, pw.enqueue_corrections, box, [self.c, item])
            self.assertEqual(box.items(), expected)
            box.pump(receiver)
        self.assertEqual(self.authorize.call_count, 2)
        self.assertEqual(self.queue.entries(), [])

    def test_both_operations_respect_outbox_ownership(self):
        box = self.create()
        with ThreadPoolExecutor(max_workers=1) as pool:
            for operation in (pw.enqueue_corrections, pw.retained_corrections):
                self.assertRaises(
                    pw.WireError, pool.submit(operation, box, [self.a]).result, timeout=5
                )
        self.assertEqual(box.pending, 0)
        box.close()
        self.reject(box, [self.a])
        self.reject(self.queue, [self.a])
