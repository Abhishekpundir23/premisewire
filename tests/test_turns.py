"""Durable clarification lifecycle, including independent confirmation and lost results."""

import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from itertools import product
from pathlib import Path
from unittest.mock import Mock

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply
from premisewire.turns import TurnStore

ROOT = Path(__file__).resolve().parents[1]
A, B = (
    json.loads((ROOT / f"examples/rerun/{side}.json").read_bytes()) for side in ("before", "after")
)
KEY = dict(turn="first", session="reviewer")
BASE = dict(
    case_id="parcel",
    baseline=A["fingerprint"],
    observed=B["fingerprint"],
    anchor="status",
    mode="direct",
)
CONFIG = KEY | BASE | dict(grant="both", expires_at=200)


class TurnTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "store %#.db"
        self.now = 100
        self.store = TurnStore.create(self.path, clock=lambda: self.now)
        self.other = TurnStore(self.path, clock=lambda: self.now)
        self.q = self.store.issue(**CONFIG)
        self.wire = canonical(clarification_reply(self.q, "status"))
        self.load = Mock(return_value=(A, B))
        self.latest = Mock(return_value=B["fingerprint"])

    def run_turn(self, **kwargs):
        opts = KEY | dict(wire=self.wire, confirmed="status", load=self.load, latest=self.latest)
        return self.other.finish(**(opts | kwargs))

    def state(self):
        return self.store.status(**KEY)["state"]

    def consumed(self, expected):
        self.assertEqual(self.state(), expected)
        self.load.reset_mock()
        self.latest.reset_mock()
        with self.assertRaisesRegex(WireError, "consumed"):
            self.run_turn()
        self.load.assert_not_called()
        self.latest.assert_not_called()
        with self.assertRaises(WireError):
            self.store.issue(**CONFIG)
        self.assertEqual(self.state(), expected)

    def test_commit_claim_before_read_and_store_no_answer(self):
        def load():
            self.assertEqual(self.state(), "claimed")
            with self.assertRaisesRegex(WireError, "consumed"):
                self.run_turn()
            return A, B

        self.load.side_effect = load
        self.assertEqual(self.run_turn(), dict(outcome="answered", answer={"status": B["status"]}))
        self.load.assert_called_once_with()
        self.latest.assert_called_once_with()
        self.consumed("answered")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                [r[1] for r in db.execute("PRAGMA table_info(turns)")],
                ["turn", "session", "question", "expires_at", "permission", "state", "successor"],
            )
            self.assertEqual(
                db.execute("SELECT question FROM turns").fetchone()[0], canonical(self.q)
            )

    def test_cancel_during_read_does_not_release_answer(self):
        self.latest.side_effect = lambda: (
            self.store.close(**KEY, reason="cancelled"),
            B["fingerprint"],
        )[1]
        self.assertEqual(self.run_turn(), dict(outcome="cancelled", answer=None))
        self.consumed("cancelled")

    def test_wrong_session_cannot_change_turn(self):
        other = KEY | dict(session="another")
        for op in [
            lambda: self.run_turn(session="another"),
            lambda: self.store.status(**other),
            lambda: self.store.close(**other, reason="cancelled"),
            lambda: self.store.restrict(**other, grant="none"),
            lambda: self.store.issue(
                **(CONFIG | dict(turn="next", session="another", replaces="first"))
            ),
        ]:
            with self.assertRaises(WireError):
                op()
        self.assertEqual(self.state(), "pending")
        self.load.assert_not_called()
        self.assertEqual(self.run_turn()["outcome"], "answered")

    def test_expiry_commits_before_even_a_bad_reply(self):
        self.now = 200
        self.assertEqual(self.run_turn(wire=b"!"), dict(outcome="expired", answer=None))
        self.now = 100
        self.load.assert_not_called()
        self.consumed("expired")

    def test_rejected_replacement_still_consumes_expired_predecessor(self):
        self.now = 200
        with self.assertRaisesRegex(WireError, "closed"):
            self.store.issue(**(CONFIG | dict(turn="next", expires_at=250, replaces="first")))
        self.now = 101
        self.consumed("expired")
        with self.assertRaisesRegex(WireError, "unknown"):
            self.other.status(session="reviewer", turn="next")

    def test_expiry_during_work_committed_before_return(self):
        def latest():
            self.now = 200
            return B["fingerprint"]

        self.assertEqual(self.run_turn(latest=latest), dict(outcome="expired", answer=None))
        self.now = 101
        self.consumed("expired")

    def test_unknown_clock_and_invalid_deadlines(self):
        for invalid in (-1, 1.5, True, 2**53, "300", None):
            with self.subTest(invalid=invalid), self.assertRaises(WireError):
                self.store.issue(**(CONFIG | dict(turn="other", expires_at=invalid)))
            with self.assertRaises(WireError):
                TurnStore(self.path, clock=lambda v=invalid: v).status(**KEY)
        self.assertEqual(self.state(), "pending")

    def test_replacement_must_be_new_and_in_the_same_case(self):
        new = CONFIG | dict(turn="next", replaces="first")
        for invalid in (dict(case_id="different"), dict(turn="first"), dict(expires_at=100)):
            with self.assertRaises(WireError):
                self.store.issue(**(new | invalid))
            self.assertEqual(self.state(), "pending")
        question = self.store.issue(**new)
        self.assertEqual(self.other.status(**KEY)["successor"], "next")
        self.consumed("replaced")
        self.assertNotEqual(self.q, question)
        with self.assertRaisesRegex(WireError, "does not match"):
            self.run_turn(turn="next")
        self.assertEqual(self.store.status(session="reviewer", turn="next")["state"], "failed")
        self.load.assert_not_called()

    def test_atomic_replacement_rollback_if_close_fails(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER refuse BEFORE UPDATE ON turns
                      BEGIN SELECT RAISE(ABORT,'write failed'); END""")
        with self.assertRaisesRegex(WireError, "write failed"):
            self.store.issue(**(CONFIG | dict(turn="next", replaces="first")))
        self.assertEqual(self.state(), "pending")
        with self.assertRaisesRegex(WireError, "unknown"):
            self.other.status(session="reviewer", turn="next")

    def test_final_write_failure_does_not_return_answer_or_reopen(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER refuse BEFORE UPDATE ON turns WHEN OLD.state='claimed'
                         BEGIN SELECT RAISE(ABORT,'write failed'); END""")
        with self.assertRaisesRegex(WireError, "write failed"):
            self.run_turn()
        self.load.assert_called_once_with()
        self.latest.assert_called_once_with()
        self.consumed("claimed")

    def test_no_reactivation_by_a_late_close_or_narrowing(self):
        self.assertEqual(self.store.restrict(**KEY, grant="receipt"), "pending")
        for grant in ["both", "status", "unknown"]:
            with self.assertRaises(WireError):
                self.other.restrict(**KEY, grant=grant)
        self.assertEqual(self.run_turn(), dict(outcome="denied", answer=None))
        self.load.assert_not_called()
        self.latest.assert_not_called()
        self.assertEqual(self.store.close(**KEY, reason="cancelled"), "denied")
        self.assertEqual(self.store.restrict(**KEY, grant="none"), "denied")
        self.consumed("denied")

    def test_trusted_stop_cannot_be_overwritten(self):
        for reason in ("cancelled", "skipped", "unsupported"):
            self.store.issue(**(CONFIG | dict(turn=reason)))
            key = KEY | dict(turn=reason)
            self.assertEqual(self.other.close(**key, reason=reason), reason)
            self.assertEqual(self.store.close(**key, reason="cancelled"), reason)
            with self.assertRaisesRegex(WireError, "consumed"):
                self.run_turn(turn=reason, wire=b"malformed")
        self.load.assert_not_called()

    def test_malformed_reply_and_reader_failure_are_terminal(self):
        with self.assertRaises(WireError):
            self.run_turn(wire=b"invalid")
        self.load.assert_not_called()
        self.consumed("failed")
        q = self.store.issue(**(CONFIG | dict(turn="next")))
        self.load.side_effect = OSError("offline")
        with self.assertRaisesRegex(OSError, "offline"):
            self.run_turn(wire=clarification_reply(q, "status"), turn="next")
        self.latest.assert_not_called()
        self.assertEqual(self.other.status(session="reviewer", turn="next")["state"], "failed")
        with self.assertRaisesRegex(WireError, "consumed"):
            self.run_turn(turn="next")

    def test_open_never_creates_or_reinitializes(self):
        with self.assertRaises(WireError):
            TurnStore.create(self.path)
        missing = self.path.with_name("missing")
        with self.assertRaises(WireError):
            TurnStore(missing).status(**KEY)
        self.assertFalse(missing.exists())
        for name in (":memory:", "-", ""):
            with self.assertRaises(WireError):
                TurnStore.create(name)
        for pragma in ("application_id=0", "user_version=2"):
            with closing(sqlite3.connect(self.path)) as db:
                db.execute("PRAGMA application_id=0x50575431")
                db.execute(f"PRAGMA {pragma}")
            with self.assertRaisesRegex(WireError, "turn store"):
                self.run_turn()
        self.load.assert_not_called()

    def test_results_match_existing_live_handle(self):
        choices = {
            "direct": ("status", "receipt", "both", "clarify"),
            "focused": ("keep", "switch", "add", "clarify"),
        }
        heads = [B["fingerprint"], A["fingerprint"], None]
        for n, (mode, anchor, i) in enumerate(product(choices, ("status", "receipt"), range(4))):
            choice = choices[mode][i]
            for j, head in enumerate(heads):
                turn = f"t{n}-{j}"
                opts = BASE | dict(turn=turn, anchor=anchor, mode=mode)
                live = Clarification(**opts)
                q = self.store.issue(**(CONFIG | opts))
                self.assertEqual(q, live.question)
                wire = canonical(clarification_reply(q, choice))
                selected = choice if mode == "direct" else ("both" if choice == "add" else "status")
                options = dict(confirmed=selected, load=self.load, latest=lambda pin=head: pin)
                expected = live.finish(wire, state="active", grant="both", **options)
                actual = self.other.finish(wire, session="reviewer", turn=turn, **options)
                self.assertEqual(actual, expected)
                self.assertEqual(
                    self.store.status(turn=turn, session="reviewer")["state"], expected["outcome"]
                )


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class NativeTurnTests(unittest.TestCase):
    def test_node_suite(self):
        if subprocess.run(
            ["node", "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode:
            self.skipTest("requires node:sqlite")
        run = subprocess.run(
            ["node", "--test", "integrations/node/turns.test.mjs"],
            capture_output=True,
            timeout=30,
            cwd=ROOT,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
