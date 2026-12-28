"""Interrupt and race reviewed edits against an actual replica and review log."""

import multiprocessing
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

import premisewire as pw
from examples.correction_choices_demo import REQUEST, THREAD
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import prepare


def _open(root):
    policy, _ = pw.parse(THREAD)
    return pw.Replica(root / "replica.db", policy), pw.CorrectionQueue(root / "review.db")


def _access(replica, generation=1):
    def permission():
        if generation is None:
            return None
        return dict(
            pin=replica.journal("desk").pin,
            writer="qa",
            generation=generation,
            scope="correction-write",
        )

    return dict(receiver="desk", latest=Reader().latest, permission=permission)


def _interrupt(root, edit, data, phase):
    replica, queue = _open(root)
    transaction = replica._transaction

    @contextmanager
    def boundary(*, write=False):
        with transaction(write=write) as db:
            if write and phase == "retract":
                db.create_function("stop_writer", 0, lambda: os._exit(73))
                db.execute("""CREATE TEMP TRIGGER interrupt AFTER INSERT ON pw_events
                    WHEN NEW.kind='retract' BEGIN SELECT stop_writer(); END""")
            yield db
            if write:
                # Require both the event group and its receipt in the same transaction.
                count = db.execute("SELECT count(*) FROM pw_correction_edits").fetchone()
                events = db.execute("SELECT count(*) FROM pw_events").fetchone()
                if not db.in_transaction or count != (1,) or events != (10,):
                    raise AssertionError("missing atomic correction")
                if phase == "before":
                    os._exit(73)
        if write and phase == "after":
            os._exit(73)

    replica._transaction = boundary
    pw.confirm_correction(replica, queue, edit, data, approved=True, **_access(replica))
    raise AssertionError("missed the interruption point")


class CorrectionEditRestartTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        pw.CorrectionQueue.create(self.root / "review.db")
        replica, queue = _open(self.root)
        _, events = pw.parse(THREAD)
        for e in events:
            replica.record(e.agent, e.kind, e.value, e.evidence)
        self.before = replica.journal("desk")
        desk = Reader()
        self.assertEqual(self.before.pin, desk.current.pin)
        packet = prepare(queue, desk, "map-a", "qa:4")
        receipt = queue.submit(
            packet,
            self.before,
            REQUEST,
            "qa:4",
            conversation="map-a",
            stage="expanded",
            **desk.access,
        )
        self.edit = pw.CorrectionEdit(
            conversation="map-a",
            sequence=receipt["sequence"],
            stage="expanded",
            writer="qa",
            target="qa:4",
            request=REQUEST,
            replacement="east.midnight",
            evidence="The verified East midnight export passed.",
        )
        self.data = encode(pw.preview_correction(replica, queue, self.edit, **_access(replica)))

    def interrupt(self, phase):
        worker = multiprocessing.get_context("spawn").Process(
            target=_interrupt, args=(self.root, self.edit, self.data, phase)
        )
        worker.start()
        try:
            worker.join(20)
            self.assertEqual(worker.exitcode, 73)
        finally:
            if worker.is_alive():
                worker.kill()
                worker.join(10)
            worker.close()

    def confirm(self, edit, data, *, generation=1, barrier=None):
        replica, queue = _open(self.root)
        access = _access(replica, generation)
        if barrier:
            barrier.wait(timeout=10)
        return pw.confirm_correction(replica, queue, edit, data, approved=True, **access)

    def check_commit(self, edit, data):
        replica, queue = _open(self.root)
        current = replica.journal("desk")
        tail = current.events[len(self.before.events) :]
        expected = [("retract", "qa:4")]
        if edit.replacement:
            expected.append(("assert", edit.replacement))
        self.assertEqual([(e.kind, e.value) for e in tail], expected)
        self.assertTrue(all(e.evidence == edit.evidence and e.agent == "qa" for e in tail))
        self.assertEqual(
            current.boundaries,
            self.before.boundaries + [dict(kind="commit", events=[e.id for e in tail])],
        )
        checked = pw.verify_correction_change(
            data, self.before, current, edit, review_id=pw.correction_queue_id(queue), generation=1
        )
        self.assertEqual(encode(checked), data)
        self.assertEqual(queue.status("map-a"), dict(stage="recorded", sequence=1))
        with closing(sqlite3.connect(replica.path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(
                db.execute("SELECT count(*) FROM pw_correction_edits").fetchone(), (1,)
            )

    def test_exit_during_retraction_and_before_commit_recovers_neither_events_nor_receipt(self):
        for phase in ("retract", "before"):
            self.interrupt(phase)
            replica, _ = _open(self.root)
            self.assertEqual(replica.journal("desk").pin, self.before.pin)
        result = self.confirm(self.edit, self.data)
        self.assertEqual(result["outcome"], "recorded")
        self.check_commit(self.edit, self.data)

    def test_sqlite_abort_after_both_event_inserts_rolls_back_the_group(self):
        replica, _ = _open(self.root)
        with closing(sqlite3.connect(replica.path)) as db:
            db.execute("""CREATE TRIGGER stop_group AFTER INSERT ON pw_commits
                BEGIN SELECT RAISE(ABORT, 'injected group failure'); END""")
            self.assertRaises(pw.WireError, self.confirm, self.edit, self.data)
            self.assertEqual(replica.journal("desk").pin, self.before.pin)
            db.execute("DROP TRIGGER stop_group")
        self.assertEqual(self.confirm(self.edit, self.data)["outcome"], "recorded")
        self.check_commit(self.edit, self.data)

    def test_lost_result_needs_current_permission_and_returns_the_original_change(self):
        self.interrupt("after")
        self.check_commit(self.edit, self.data)
        for _ in range(2):
            reply = self.confirm(self.edit, self.data)
            self.assertEqual(reply["outcome"], "duplicate")
            self.assertEqual(encode(reply["change"]), self.data)
        for generation in (None, 2):
            self.assertRaises(
                pw.WireError, self.confirm, self.edit, self.data, generation=generation
            )
        self.check_commit(self.edit, self.data)

    def test_newer_publication_blocks_a_historical_retry(self):
        self.confirm(self.edit, self.data)
        replica, _ = _open(self.root)
        replica.record("ops", "retract", "ops:1", "The map was removed.")
        current = replica.journal("desk")
        self.assertRaises(pw.WireError, self.confirm, self.edit, self.data)
        self.assertEqual(replica.journal("desk").pin, current.pin)

    def test_competing_identical_approvals_append_one_group(self):
        barrier = Barrier(4)
        with ThreadPoolExecutor(max_workers=4) as pool:
            calls = [
                pool.submit(self.confirm, self.edit, self.data, barrier=barrier) for _ in range(4)
            ]
            replies = [call.result(timeout=25) for call in calls]
        self.assertCountEqual([r["outcome"] for r in replies], ["recorded"] + ["duplicate"] * 3)
        self.assertTrue(all(encode(r["change"]) == self.data for r in replies))
        self.check_commit(self.edit, self.data)

    def test_competing_withdrawal_and_replacement_cannot_both_succeed(self):
        replica, queue = _open(self.root)
        withdrawal = replace(self.edit, replacement=None, evidence="The test run was inconclusive.")
        data = encode(pw.preview_correction(replica, queue, withdrawal, **_access(replica)))
        candidates = [(self.edit, self.data), (withdrawal, data)]
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(self.confirm, *pair, barrier=barrier) for pair in candidates]
            errors = [call.exception(timeout=25) for call in calls]
        self.assertEqual(errors.count(None), 1)
        winner = errors.index(None)
        self.assertIsInstance(errors[1 - winner], pw.WireError)
        self.assertEqual(calls[winner].result()["outcome"], "recorded")
        self.assertRaises(pw.WireError, self.confirm, *candidates[1 - winner])
        self.check_commit(*candidates[winner])
