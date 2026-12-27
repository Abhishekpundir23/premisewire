"""Terminate a sender inside each SQLite write and between commit and return."""

import multiprocessing
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def _resolve(caller, action):
    desk = Reader()
    return pw.CorrectionAction(
        desk.current, REQUEST, "qa:4", conversation=action, stage="expanded", **desk.access
    )


def _interrupt(path, log, entries, when):
    allowed = {(e.caller, e.action): e.packet for e in entries}

    def authorize(caller, action, packet):
        return allowed.get((caller, action)) == packet

    with pw.CorrectionOutbox(path, authorize, policy="immediate") as box:
        db = box._db
        db.create_function("interrupt_sender", 0, lambda: os._exit(73))
        if when == "insert":
            db.execute("""CREATE TEMP TRIGGER interrupt AFTER INSERT ON outbox
                WHEN NEW.action='revoked' BEGIN SELECT interrupt_sender(); END""")
        elif when == "commit":
            # The final identity check runs after commit, before enqueue returns.
            check = box._check_file

            def interrupt_after_commit():
                check()
                if db.total_changes == len(entries) and not db.in_transaction:
                    os._exit(73)

            box._check_file = interrupt_after_commit

        if not pw.enqueue_corrections(box, entries) or when != "collect":
            raise AssertionError("missed the interruption point")

        del allowed["qa", "revoked"]
        with pw.CorrectionReceiver(pw.CorrectionQueue(log), _resolve) as receiver:
            updates = box.pump(receiver)
            if [u.status for u in updates] != ["pending", "denied", "pending"]:
                raise AssertionError("wrong authorization outcome")
        # Both decisions committed. Interrupt removal of the second receipt.
        db.execute("""CREATE TEMP TRIGGER interrupt BEFORE DELETE ON outbox
            WHEN OLD.action='last' AND NOT EXISTS (SELECT 1 FROM outbox WHERE action='first')
            BEGIN SELECT interrupt_sender(); END""")
        box.pump(receiver)
        raise AssertionError("receipt collection was not interrupted")


class BatchRestartTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path, self.log = root / "outbox.sqlite", root / "review.sqlite"
        queue = pw.CorrectionQueue.create(self.log)
        self.entries = tuple(
            pw.OutboxEntry(prepare(queue, Reader(), name, "qa:4"), caller="qa", action=name)
            for name in ("first", "revoked", "last")
        )

    def interrupt(self, when):
        with pw.CorrectionOutbox.create(self.path, lambda *_: True, capacity=4) as box:
            if when != "collect":
                self.assertTrue(box.enqueue(self.entries[0].packet, caller="ops", action="prior"))
        child = multiprocessing.get_context("spawn").Process(
            target=_interrupt, args=(self.path, self.log, self.entries, when)
        )
        child.start()
        try:
            child.join(20)
            self.assertEqual(child.exitcode, 73)
        finally:
            if child.is_alive():
                child.kill()
                child.join(10)
            child.close()

    def test_interrupted_save_preserves_only_prior_rows_and_can_be_retried(self):
        self.interrupt("insert")
        with pw.CorrectionOutbox(self.path, lambda *_: True) as box:
            self.assertIsNone(pw.retained_corrections(box, self.entries))
            self.assertEqual(box.items(), (pw.CorrectionDelivery("ops", "prior", "ready"),))
            self.assertTrue(pw.enqueue_corrections(box, self.entries))
            self.assertEqual(box.pending, 4)

    def test_lost_save_result_reconciles_all_bytes_before_sending(self):
        self.interrupt("commit")
        authorize = Mock(return_value=True)
        with pw.CorrectionOutbox(self.path, authorize) as box:
            saved = tuple(pw.CorrectionDelivery("qa", e.action, "ready") for e in self.entries)
            self.assertEqual(pw.retained_corrections(box, self.entries), saved)
            self.assertEqual(box.items(), (pw.CorrectionDelivery("ops", "prior", "ready"), *saved))
            self.assertRaises(pw.WireError, pw.enqueue_corrections, box, self.entries)
            authorize.assert_not_called()
        self.assertEqual(pw.CorrectionQueue(self.log).entries(), [])

    def test_interrupted_collection_holds_both_receipts_and_preserves_the_denial(self):
        self.interrupt("collect")
        queue = pw.CorrectionQueue(self.log)
        expected = [
            dict(sequence=i, conversation=k, stage="expanded", selection="qa:4")
            for i, k in enumerate(("first", "last"), 1)
        ]
        self.assertEqual(queue.entries(), expected)
        authorize = Mock(return_value=True)
        with (
            pw.CorrectionOutbox(self.path, authorize, policy="immediate") as box,
            pw.CorrectionReceiver(queue, _resolve) as receiver,
        ):
            held = pw.retained_corrections(box, self.entries)
            self.assertEqual([e.status for e in held], ["uncertain", "denied", "uncertain"])
            self.assertEqual(box.pump(receiver), ())
            authorize.assert_not_called()
            self.assertRaises(pw.WireError, box.recover, caller="qa", action="revoked")
            for name in ("first", "last"):
                box.recover(caller="qa", action=name)
            box.pump(receiver)
            receiver.close(10)
            receipts = box.pump(receiver)
            self.assertEqual(
                [
                    (u.action, u.status, u.receipt["outcome"], u.receipt["sequence"])
                    for u in receipts
                ],
                [("first", "confirmed", "duplicate", 1), ("last", "confirmed", "duplicate", 2)],
            )
            self.assertEqual(
                authorize.call_args_list,
                [call("qa", e.action, e.packet) for e in self.entries[::2]],
            )
            self.assertEqual(box.items(), (pw.CorrectionDelivery("qa", "revoked", "denied"),))
        self.assertEqual(pw.CorrectionQueue(self.log).entries(), expected)
