"""State transitions at the observer, the worker and the boundary between them."""

import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply
from premisewire.tracked import TrackedTurnStore
from premisewire.turns import TurnStore

ROOT = Path(__file__).resolve().parents[1]
A, B = (
    json.loads((ROOT / f"examples/rerun/{side}.json").read_bytes()) for side in ("before", "after")
)
PIN = B["fingerprint"]
OTHER = A["fingerprint"]
KEY = dict(session="desk", turn="first")
CONFIG = dict(
    case_id="parcel",
    turn=KEY["turn"],
    mode="focused",
    anchor="status",
    baseline=OTHER,
    observed=PIN,
)
OPTIONS = CONFIG | dict(session=KEY["session"], grant="both", expires_at=200, revision=5)


class TrackedTurns(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "current.db"
        self.now = 100
        self.desk = TrackedTurnStore.create(self.path, clock=lambda: self.now)
        self.reader = TrackedTurnStore(self.path, clock=lambda: self.now)
        self.load = Mock(return_value=(A, B))
        self.latest = Mock(return_value=PIN)

    def publish(self, revision=5, pin=PIN, subject="parcel"):
        return self.desk.publish(case_id=subject, revision=revision, fingerprint=pin)

    def open(self):
        self.publish()
        self.question = self.desk.issue(**OPTIONS)
        self.wire = canonical(clarification_reply(self.question, "switch"))

    def finish(self, **kwargs):
        return self.reader.finish(
            **(
                KEY
                | dict(wire=self.wire, confirmed="receipt", load=self.load, latest=self.latest)
                | kwargs
            )
        )

    def assert_closed(self, outcome):
        status = self.reader.status(**KEY)
        self.assertEqual(status["state"], outcome)
        self.assertEqual(status["revision"], 5)
        self.assertNotIn("answer", status)
        with self.assertRaisesRegex(WireError, "consumed"):
            self.finish(load=self.fail, latest=self.fail)

    def test_publications_survive_restart_and_reject_conflicts_and_delays(self):
        with self.assertRaisesRegex(WireError, "no published"):
            self.reader.head(case_id="parcel")
        head = self.publish()
        self.assertEqual(head, dict(case="parcel", revision=5, fingerprint=PIN))
        self.assertEqual(self.publish(), head)
        for old, pin in [(4, PIN), (3, None), (5, OTHER), (5, None)]:
            with self.subTest(revision=old, pin=pin), self.assertRaises(WireError):
                self.publish(old, pin)
            self.assertEqual(TrackedTurnStore(self.path).head(case_id="parcel"), head)
        outage = self.publish(10, None)
        self.assertEqual(self.publish(10, None), outage)
        self.assertIsNone(self.reader.head(case_id="parcel")["fingerprint"])
        self.assertEqual(self.publish(2**53 - 1)["revision"], 2**53 - 1)

    def test_invalid_publication_never_changes_head(self):
        head = self.publish()
        for revision in (None, True, False, 0, -1, 6.0, "6", 2**53):
            with self.subTest(revision=revision), self.assertRaises(WireError):
                self.publish(revision)
        for pin in ("", PIN.upper(), PIN + "\n", False, b"abc", 0):
            with self.assertRaises(WireError):
                self.publish(6, pin)
        for case in ("Parcel", "parcel.a", "a" * 49, 1):
            with self.assertRaises(WireError):
                self.publish(6, PIN, case)
        self.assertEqual(self.reader.head(case_id="parcel"), head)

    def test_concurrent_authorities_never_overwrite_a_higher_revision(self):
        self.publish()
        barrier = Barrier(6)

        def send(revision):
            barrier.wait(timeout=10)
            try:
                return self.publish(revision)["revision"]
            except WireError as error:
                self.assertIn("stale", str(error))
                return None

        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(send, [8, 7, 6, 12, 9, 11]))
        self.assertIn(12, results)
        self.assertEqual(self.reader.head(case_id="parcel")["revision"], 12)

    def test_wrong_store_never_falls_back_to_untracked_checks(self):
        self.open()
        v1 = TurnStore(self.path, clock=lambda: 100)
        with self.assertRaisesRegex(WireError, "v1"):
            v1.finish(self.wire, **KEY, confirmed="receipt", load=self.fail, latest=self.fail)
        other = self.path.with_name("old.db")
        legacy = TurnStore.create(other, clock=lambda: 100)
        with self.assertRaisesRegex(WireError, "tracked"):
            legacy.issue(**OPTIONS)
        legacy.issue(**(OPTIONS | dict(revision=None)))
        with self.assertRaisesRegex(WireError, "v2"):
            TrackedTurnStore(other).head(case_id="parcel")
        self.assertEqual(legacy.status(**KEY)["state"], "pending")
        self.assertEqual(self.desk.status(**KEY)["state"], "pending")

    def test_failed_issue_and_failed_replacement_roll_back(self):
        with self.assertRaises(WireError):
            self.desk.issue(**OPTIONS)
        self.open()
        successor = OPTIONS | dict(turn="second", replaces="first")
        for override in [
            dict(observed=OTHER),
            dict(revision=None),
            dict(revision=6),
            dict(revision=4),
            dict(revision=True),
        ]:
            with self.assertRaises(WireError):
                self.desk.issue(**(successor | override))
            self.assertEqual(self.reader.status(**KEY)["state"], "pending")
            with self.assertRaisesRegex(WireError, "unknown"):
                self.reader.status(session="desk", turn="second")
        self.publish(6, None)
        with self.assertRaises(WireError):
            self.desk.issue(**(successor | dict(revision=6)))
        self.publish(7)
        q = self.desk.issue(**(successor | dict(revision=7)))
        self.assert_closed("replaced")
        self.assertEqual(self.reader.status(**KEY)["successor"], q["turn"])
        self.assertEqual(
            self.finish(turn="second", wire=clarification_reply(q, "switch"))["outcome"], "answered"
        )

    def test_no_change_to_question_and_no_cross_case_invalidation(self):
        self.open()
        self.assertEqual(self.question, Clarification(**CONFIG).question)
        self.publish(500, None, "other")
        self.latest.side_effect = lambda: self.publish()["fingerprint"]
        self.assertEqual(self.finish(), dict(outcome="answered", answer={"receipt_current": False}))
        self.publish(100, None)
        self.assert_closed("answered")
        history = self.desk.status(**KEY)
        self.assertEqual(
            (history["publication"], history["published_revision"]), ("unavailable", 100)
        )
        self.load.assert_called_once_with()
        self.latest.assert_called_once_with()

    def test_new_revision_even_with_same_fingerprint_closes_every_bound_session(self):
        self.open()
        second = KEY | dict(session="another", turn="second")
        self.desk.issue(**(OPTIONS | second))
        self.publish(6, OTHER)
        self.publish(7)
        for key in (KEY, second):
            self.assertEqual(self.finish(**key, wire=b"!"), dict(outcome="superseded", answer=None))
        self.load.assert_not_called()
        self.latest.assert_not_called()
        self.assert_closed("superseded")

    def test_new_outage_prevents_a_read(self):
        self.open()
        self.publish(7, None)
        self.assertEqual(self.finish(), dict(outcome="unavailable", answer=None))
        self.load.assert_not_called()
        self.assert_closed("unavailable")

    def test_an_external_observation_can_still_reject_a_missing_publication(self):
        self.open()
        self.latest.return_value = OTHER
        self.assertEqual(self.finish(), dict(outcome="superseded", answer=None))
        self.assert_closed("superseded")
        self.assertEqual(self.desk.status(**KEY)["publication"], "matched")

    def test_after_last_sample_but_before_write(self):
        self.open()

        def latest():
            sample = PIN
            self.publish(6)
            return sample

        self.assertEqual(self.finish(latest=latest), dict(outcome="superseded", answer=None))
        self.load.assert_called_once_with()
        self.assert_closed("superseded")

    def test_authority_stop_precedes_evidence_change(self):
        self.open()

        def latest():
            self.publish(6, None)
            self.desk.close(**KEY, reason="cancelled")
            return PIN

        self.assertEqual(self.finish(latest=latest), dict(outcome="cancelled", answer=None))
        self.assert_closed("cancelled")

    def test_expiry_precedes_supersession(self):
        self.open()
        self.publish(6)
        self.now = 200
        self.assertEqual(self.finish()["outcome"], "expired")
        self.load.assert_not_called()
        self.assert_closed("expired")

    def test_invalid_binding_cannot_admit_a_worker(self):
        self.open()
        for sql in [
            "UPDATE heads SET revision=4",
            "UPDATE heads SET revision=5,fingerprint=NULL",
            "DELETE FROM heads",
            "DELETE FROM bindings",
        ]:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute(sql)
            with self.assertRaises(WireError):
                self.finish()
        self.load.assert_not_called()

    def test_rewritten_binding_cannot_let_an_old_worker_finish(self):
        self.open()

        def latest():
            self.publish(6)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("UPDATE bindings SET revision=6")
            return PIN

        with self.assertRaisesRegex(WireError, "binding changed"):
            self.finish(latest=latest)
        self.assertEqual(self.reader.status(**KEY)["state"], "failed")
