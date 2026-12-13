"""Race an authority publication and recover committed decisions across process exits."""

import multiprocessing
import os
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import AcceptanceLog, ReplyInbox, canonical, issue_reply, verify_reply

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_ID = "review-29"
_ROUTE = dict(authority="builds", destination="desk")
_REVIEW = dict(before=_BEFORE, reviewed=_REVIEWED, request=_ID)
_SPAWN = multiprocessing.get_context("spawn")


def _worker(path, method, kwargs, *, crash=None, barrier=None, pipe=None):
    store = AcceptanceLog(path) if method == "record" else ReplyInbox(path)
    transaction = store._transaction

    @contextmanager
    def boundary(*, write=False, **options):
        if write and barrier is not None:
            barrier.wait(timeout=15)
        with transaction(write=write, **options) as db:
            yield db
            if write and crash:
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected an uncommitted change")
                if crash == "before":
                    os._exit(71)
        if write and crash == "after":
            os._exit(72)

    store._transaction = boundary
    result = getattr(store, method)(**kwargs)
    if pipe is not None:
        pipe.send(result)


class AcceptanceProcessTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.authority = Path(tmp.name) / "authority.db"
        self.archive = Path(tmp.name) / "archive.db"
        ReplyInbox(self.authority).publish(_REVIEWED, expected_revision=0)
        # Observe writes inside their own transactions. Repeating a write with
        # the same value would otherwise be invisible in the final record.
        with closing(sqlite3.connect(self.authority)) as db:
            db.executescript("""
                CREATE TABLE decisions(revision INTEGER);
                CREATE TRIGGER observe_decision AFTER UPDATE OF completion ON requests
                WHEN NEW.completion IS NOT NULL
                BEGIN
                    INSERT INTO decisions SELECT revision FROM checkpoint;
                END;
            """)
        with AcceptanceLog(self.archive)._transaction(write=True) as db:
            db.execute("CREATE TABLE archived(revision INTEGER)")
            for op in ("INSERT", "UPDATE"):
                db.execute(f"""CREATE TRIGGER observe_{op} AFTER {op} ON entries
                    BEGIN INSERT INTO archived VALUES (NEW.revision); END""")

    def register(self, node):
        ReplyInbox(self.authority).register(
            **_REVIEW, node=node, authority="builds", archive="desk"
        )
        return dict(reply=canonical(issue_reply(**_REVIEW, node=node)).encode(), request=_ID)

    def start(self, method, kwargs, **options):
        path = self.archive if method == "record" else self.authority
        worker = _SPAWN.Process(target=_worker, args=(path, method, kwargs), kwargs=options)
        worker.start()

        def cleanup():
            if worker.is_alive():
                worker.kill()
            worker.join(timeout=5)
            worker.close()

        self.addCleanup(cleanup)
        return worker

    def interrupt(self, method, kwargs, stage):
        process = self.start(method, kwargs, crash=stage)
        process.join(timeout=20)
        self.assertEqual(process.exitcode, 71 if stage == "before" else 72)

    def race(self, *operations):
        barrier = _SPAWN.Barrier(len(operations))
        workers = []
        for method, kwargs in operations:
            reader, writer = _SPAWN.Pipe(duplex=False)
            self.addCleanup(reader.close)
            with writer:
                worker = self.start(method, kwargs, barrier=barrier, pipe=writer)
            workers.append((worker, reader))
        results = []
        for worker, reader in workers:
            self.assertTrue(reader.poll(20), "worker did not respond")
            results.append(reader.recv())
            worker.join(timeout=5)
            self.assertEqual(worker.exitcode, 0)
        return results

    def assert_writes(self, decisions, archived):
        with closing(sqlite3.connect(self.authority)) as db:
            self.assertEqual(
                [r for (r,) in db.execute("SELECT revision FROM decisions")], decisions
            )
        with closing(sqlite3.connect(self.archive)) as db:
            self.assertEqual([r for (r,) in db.execute("SELECT revision FROM archived")], archived)

    def assert_queue(self, pending):
        rows = ReplyInbox(self.authority).unconfirmed()["requests"]
        self.assertEqual(rows, [dict(**_ROUTE, request=_ID)] if pending else [])

    def check_publication_race(self, node):
        deliver = ("deliver", self.register(node))
        publish = ("publish", dict(source=_LATEST, expected_revision=1))
        a, b, head = self.race(deliver, deliver, publish)
        box = ReplyInbox(self.authority)
        self.assertEqual(box.checkpoint(), head)
        self.assertEqual(head["revision"], 2)
        first = min(a["revision"], b["revision"])
        saved = box.acceptance(_ID)
        for row in (a, b):
            latest = {1: _REVIEWED, 2: _LATEST}[row["revision"]]
            expected = verify_reply(deliver[1]["reply"], **_REVIEW, node=node, latest=latest)
            self.assertEqual(row["delivery"], expected)
            self.assertEqual(row["acceptance"], saved)
        if first == 2 and node == "qa":
            self.assertEqual([a["outcome"], b["outcome"]], ["stale", "stale"])
            self.assertIsNone(saved)
            self.assert_queue(False)
            self.assert_writes([], [])
        else:
            self.assertCountEqual([a["outcome"], b["outcome"]], ["recorded", "duplicate"])
            winner = a if a["outcome"] == "recorded" else b
            self.assertEqual(winner["revision"], first)
            self.assertTrue(winner["delivery"]["current"])
            self.assertEqual(saved["revision"], first)
            self.assertEqual(saved["snapshot"], winner["delivery"]["latest_snapshot"])
            self.assert_queue(True)
            self.assert_writes([first], [])

    def test_two_submissions_race_a_correction(self):
        self.check_publication_race("qa")

    def test_two_submissions_race_an_unrelated_update(self):
        self.check_publication_race("support")

    def test_competing_archives_and_confirmations_leave_one_copy(self):
        result = ReplyInbox(self.authority).deliver(**self.register("qa"))
        record = (
            "record",
            dict(
                wire=result["acceptance"],
                **_REVIEW,
                **_ROUTE,
                node="qa",
                accepted=_REVIEWED,
                revision=1,
            ),
        )
        a, b = self.race(record, record)
        self.assertCountEqual([a["outcome"], b["outcome"]], ["archived", "duplicate"])
        self.assertEqual(a["ack"], b["ack"])
        confirm = ("confirm", dict(ack=a["ack"], request=_ID))
        x, y = self.race(confirm, confirm)
        self.assertCountEqual([x["outcome"], y["outcome"]], ["confirmed", "duplicate"])
        self.assert_queue(False)
        self.assert_writes([1], [1])

    def test_crash_before_and_after_each_commit_with_an_intervening_correction(self):
        delivery = self.register("qa")
        self.interrupt("deliver", delivery, "before")
        self.assertIsNone(ReplyInbox(self.authority).acceptance(_ID))
        self.assert_queue(False)
        self.interrupt("deliver", delivery, "after")
        box = ReplyInbox(self.authority)
        saved = box.acceptance(_ID)
        self.assertEqual(saved["revision"], 1)
        self.assert_queue(True)
        box.publish(_LATEST, expected_revision=1)
        retry = box.deliver(**delivery)
        self.assertEqual(retry["outcome"], "duplicate")
        self.assertEqual(retry["delivery"]["state"], "stale")
        self.assertEqual(retry["acceptance"], saved)

        record = dict(
            wire=canonical(saved).encode(),
            **_REVIEW,
            **_ROUTE,
            node="qa",
            accepted=_REVIEWED,
            revision=1,
        )
        self.interrupt("record", record, "before")
        self.assertIsNone(AcceptanceLog(self.archive).ack(_ID, **_ROUTE))
        self.assert_writes([1], [])
        self.interrupt("record", record, "after")
        reopened = AcceptanceLog(self.archive)
        self.assertEqual(reopened.get(_ID, **_ROUTE), saved)
        ack = reopened.ack(_ID, **_ROUTE)
        replay = reopened.record(**record)
        self.assertEqual(replay["outcome"], "duplicate")
        self.assertEqual(replay["ack"], ack)

        confirm = dict(ack=canonical(ack).encode(), request=_ID)
        self.interrupt("confirm", confirm, "before")
        self.assert_queue(True)
        self.interrupt("confirm", confirm, "after")
        self.assert_queue(False)
        final = ReplyInbox(self.authority)
        self.assertEqual(final.confirm(**confirm)["outcome"], "duplicate")
        self.assertEqual(final.acceptance(_ID), saved)
        self.assert_writes([1], [1])
