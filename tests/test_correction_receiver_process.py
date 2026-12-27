"""Recover an interrupted receiver and change a grant while its writer is busy."""

import multiprocessing
import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare

_SPAWN = multiprocessing.get_context("spawn")
_DESK = Reader()


def _action(name, latest):
    return pw.CorrectionAction(
        _DESK.current,
        REQUEST,
        "qa:4",
        conversation=name,
        stage="expanded",
        writer="qa",
        latest=latest,
    )


def _resolve(caller, name):
    return _action(name, _DESK.latest)


def _interrupt(path, packets):
    queue = pw.CorrectionQueue(path)
    submit = queue.submit
    admitted = threading.Event()

    def interrupt_after_commit(*args, **kwargs):
        submit(*args, **kwargs)
        if not admitted.wait(timeout=15):
            raise AssertionError("second ticket never arrived")
        if saved.done() or waiting.done() or receiver.pending != 2:
            raise AssertionError("expected both tickets to be pending at interruption")
        os._exit(73)

    # Stop after SQLite commits but before the worker can publish a receipt.
    queue.submit = interrupt_after_commit
    receiver = pw.CorrectionReceiver(queue, _resolve)
    saved = receiver.offer(packets["saved"], caller="qa", action="saved")
    waiting = receiver.offer(packets["waiting"], caller="qa", action="waiting")
    admitted.set()
    saved.result(timeout=20)
    raise AssertionError("unexpected receipt before crash")


def _backlog(path, packets, queued, renewed):
    checking = threading.Event()
    generations = []

    def resolve(caller, name):
        def latest():
            if name == "saved":
                checking.set()
                if not renewed.wait(timeout=15):
                    raise TimeoutError
            if name == "waiting":
                generations.append(2 if renewed.is_set() else 1)
                return dict(_DESK.latest(), generation=generations[-1])
            return _DESK.latest()

        return _action(name, latest)

    with pw.CorrectionReceiver(pw.CorrectionQueue(path), resolve, capacity=2) as receiver:
        # The first caller never collects its result. Keep its grant lookup in flight.
        receiver.offer(packets["saved"], caller="gone", action="saved")
        if not checking.wait(timeout=15):
            raise AssertionError("first lookup never started")
        stale = receiver.offer(packets["waiting"], caller="qa", action="waiting")
        if stale is None or stale.done():
            raise AssertionError("expected a waiting ticket")
        queued.set()
        try:
            stale.result(timeout=20)
        except pw.WireError:
            if set(generations) != {2}:
                raise AssertionError("expected only the renewed grant") from None
        else:
            raise AssertionError("accepted an obsolete action")
        fresh = receiver.offer(packets["next"], caller="qa", action="next")
        if fresh.result(timeout=15) != _receipt("next", "recorded", 2):
            raise AssertionError("the next caller did not get its own receipt")


def _receipt(name, outcome, sequence):
    return dict(conversation=name, stage="expanded", outcome=outcome, sequence=sequence)


class ReceiverProcessTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "queue.db"
        queue = pw.CorrectionQueue.create(self.path)
        self.packets = {
            name: prepare(queue, _DESK, name, "qa:4") for name in ("saved", "waiting", "next")
        }

    def launch(self, target, *args):
        process = _SPAWN.Process(target=target, args=(self.path, self.packets, *args))
        process.start()

        def cleanup():
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()

        self.addCleanup(cleanup)
        return process

    def check_rows(self, *names):
        self.assertEqual(
            pw.CorrectionQueue(self.path).entries(),
            [
                dict(conversation=name, stage="expanded", selection="qa:4", sequence=i)
                for i, name in enumerate(names, 1)
            ],
        )

    def test_restart_distinguishes_lost_receipt_from_lost_work(self):
        process = self.launch(_interrupt)
        process.join(timeout=25)
        self.assertEqual(process.exitcode, 73)
        self.check_rows("saved")
        with pw.CorrectionReceiver(pw.CorrectionQueue(self.path), _resolve) as receiver:
            for name, outcome, sequence in (("saved", "duplicate", 1), ("waiting", "recorded", 2)):
                ticket = receiver.offer(self.packets[name], caller="qa", action=name)
                self.assertEqual(ticket.result(timeout=15), _receipt(name, outcome, sequence))
        self.check_rows("saved", "waiting")

    def test_renewal_while_queued_and_abandoned_receipt(self):
        queued, renewed = _SPAWN.Event(), _SPAWN.Event()
        process = self.launch(_backlog, queued, renewed)
        try:
            self.assertTrue(queued.wait(timeout=20))
            self.check_rows()
        finally:
            renewed.set()
        process.join(timeout=25)
        self.assertEqual(process.exitcode, 0)
        self.check_rows("saved", "next")
