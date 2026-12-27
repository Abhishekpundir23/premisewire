"""Restart a real sender and receiver on opposite sides of a lost acknowledgement."""

import multiprocessing
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

_DESK = Reader()


def _resolve(caller, action):
    return pw.CorrectionAction(
        _DESK.current, REQUEST, "qa:4", conversation=action, stage="expanded", **_DESK.access
    )


def _states(items):
    return [(item.action, item.status) for item in items]


def _interrupt(outbox, queue, packets, inside_offer):
    admitted = Event()

    def resolve(caller, action):
        if not admitted.wait(15):
            raise TimeoutError
        if action == "waiting":
            # The first decision has committed. Its receipt is still on the sender's ticket.
            os._exit(72)
        return _resolve(caller, action)

    with (
        pw.CorrectionOutbox.create(outbox, lambda *_: True, capacity=3, policy="immediate") as box,
        pw.CorrectionReceiver(pw.CorrectionQueue(queue), resolve, capacity=2) as receiver,
    ):
        box.enqueue(packets["saved"], caller="qa", action="saved")
        if inside_offer:
            admitted.set()
            offer = receiver.offer

            def interrupt(*args, **kwargs):
                ticket = offer(*args, **kwargs)
                if ticket.result(15)["outcome"] == "recorded":
                    os._exit(71)
                raise AssertionError("expected a new decision")

            # A crash before offer returns must leave the original action on hold.
            receiver.offer = interrupt
            box.pump(receiver)
            raise AssertionError("offer did not commit")

        for name in ("waiting", "revoked"):
            box.enqueue(packets[name], caller="qa", action=name)
        states = _states(box.pump(receiver))
        if states != [("saved", "pending"), ("waiting", "pending"), ("revoked", "busy")]:
            raise AssertionError(states)
        admitted.set()
    raise AssertionError("second action did not start")


class OutboxRestartTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path, self.queue = root / "outbox.db", root / "queue.db"
        queue = pw.CorrectionQueue.create(self.queue)
        self.packets = {
            k: prepare(queue, _DESK, k, "qa:4") for k in ("saved", "waiting", "revoked", "fresh")
        }

    def interrupt(self, inside_offer):
        worker = multiprocessing.get_context("spawn").Process(
            target=_interrupt, args=(self.path, self.queue, self.packets, inside_offer)
        )
        worker.start()
        try:
            worker.join(35)
            self.assertEqual(worker.exitcode, 71 if inside_offer else 72)
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join(10)
            worker.close()
        self.check_log("saved")

    def check_log(self, *names):
        self.assertEqual(
            pw.CorrectionQueue(self.queue).entries(),
            [
                dict(sequence=i, conversation=name, stage="expanded", selection="qa:4")
                for i, name in enumerate(names, 1)
            ],
        )

    def test_loss_before_offer_returns_cannot_be_retried_automatically(self):
        self.interrupt(inside_offer=True)
        authorize = Mock(return_value=True)
        with (
            pw.CorrectionOutbox(self.path, authorize) as box,
            pw.CorrectionReceiver(pw.CorrectionQueue(self.queue), _resolve) as receiver,
        ):
            self.assertEqual(_states(box.items()), [("saved", "uncertain")])
            self.assertEqual(box.pump(receiver), ())
            authorize.assert_not_called()
            box.recover(caller="qa", action="saved")
            self.assertEqual(_states(box.pump(receiver)), [("saved", "pending")])
            receiver.close(15)
            (ack,) = box.pump(receiver)
            self.assertEqual(ack.status, "confirmed")
            self.assertEqual(
                ack.receipt,
                dict(conversation="saved", stage="expanded", sequence=1, outcome="duplicate"),
            )
            authorize.assert_called_once_with("qa", "saved", self.packets["saved"])
            self.assertEqual(box.pending, 0)
        self.check_log("saved")

    def test_restart_rechecks_busy_and_leaves_ambiguous_work_for_reconciliation(self):
        self.interrupt(inside_offer=False)
        authorize = Mock(side_effect=lambda caller, action, packet: action != "revoked")
        with (
            pw.CorrectionOutbox(self.path, authorize, policy="immediate") as box,
            pw.CorrectionReceiver(pw.CorrectionQueue(self.queue), _resolve) as receiver,
        ):
            self.assertEqual(
                _states(box.items()),
                [("saved", "uncertain"), ("waiting", "uncertain"), ("revoked", "ready")],
            )
            self.assertFalse(box.enqueue(self.packets["fresh"], caller="ops", action="fresh"))
            self.assertEqual(_states(box.pump(receiver)), [("revoked", "denied")])
            authorize.assert_called_once_with("qa", "revoked", self.packets["revoked"])
            self.check_log("saved")
            for key in ("saved", "waiting"):
                box.recover(caller="qa", action=key)
            self.assertEqual(
                _states(box.pump(receiver)), [("saved", "pending"), ("waiting", "pending")]
            )
            receiver.close(15)
            updates = box.pump(receiver)
            self.assertEqual(_states(updates), [("saved", "confirmed"), ("waiting", "confirmed")])
            self.assertEqual(
                [(u.receipt["outcome"], u.receipt["sequence"]) for u in updates],
                [("duplicate", 1), ("recorded", 2)],
            )
            self.assertEqual(
                authorize.call_args_list,
                [call("qa", k, self.packets[k]) for k in ("revoked", "saved", "waiting")],
            )
        self.check_log("saved", "waiting")

    def test_reopening_with_restored_permissions_does_not_resubmit_refusals(self):
        with (
            pw.CorrectionOutbox.create(
                self.path, lambda c, a, p: a != "revoked", policy="immediate"
            ) as box,
            pw.CorrectionReceiver(pw.CorrectionQueue(self.queue), lambda *_: None) as receiver,
        ):
            for key in ("waiting", "revoked"):
                box.enqueue(self.packets[key], caller="qa", action=key)
            self.assertEqual(
                _states(box.pump(receiver)), [("waiting", "pending"), ("revoked", "denied")]
            )
            receiver.close(15)
            self.assertEqual(_states(box.pump(receiver)), [("waiting", "uncertain")])
        authorize = Mock(return_value=True)
        with (
            pw.CorrectionOutbox(self.path, authorize) as box,
            pw.CorrectionReceiver(pw.CorrectionQueue(self.queue), _resolve) as receiver,
        ):
            self.assertRaises(pw.WireError, box.recover, caller="qa", action="revoked")
            box.enqueue(self.packets["fresh"], caller="qa", action="fresh")
            self.assertEqual(_states(box.pump(receiver)), [("fresh", "pending")])
            receiver.close(15)
            self.assertEqual(_states(box.pump(receiver)), [("fresh", "confirmed")])
            self.assertEqual(
                _states(box.items()), [("waiting", "uncertain"), ("revoked", "denied")]
            )
            authorize.assert_called_once_with("qa", "fresh", self.packets["fresh"])
        self.check_log("fresh")
