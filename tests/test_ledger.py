"""Durable pending notes must survive a reversal, stale replies and retries."""

import json
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from experiments.ledger.scenarios import histories
from premisewire import WireError, canonical
from premisewire.decision_table import offer_table, prepare_table
from premisewire.ledger import ReviewLedger
from premisewire.observer import build_feed


def updated(step, **fields):
    host = deepcopy(step.host)
    host["approval"].update(fields)
    stamp = offer_table(lambda: host["approval"], *step.args()[1:3])
    return replace(step, host=host, stamp=stamp)


def ticket(report, name):
    return next(n["ticket"] for n in report["pending"] if n["id"] == name)


class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.steps = next(h.steps for h in histories() if h.key == "b1-recovered1")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "desk #1?.sqlite"
        self.db = ReviewLedger(self.path)
        self.first, self.second, self.third, self.fourth, self.fifth = deepcopy(self.steps)

    def start(self):
        result = self.db.enroll(*self.first.args())
        self.assertEqual(result["action"], "enrolled")
        self.assertEqual(result["pending"], [])
        self.assertEqual(self.db.enroll(*self.first.args()), dict(result, action="duplicate"))
        return self.db.advance(*self.second.args())

    def test_reversal_keeps_conflict_pending_until_explicit_acknowledgment(self):
        result = self.start()
        self.assertEqual(result["action"], "advanced")
        self.assertEqual(
            [n["id"] for n in result["pending"]], ["review", "release", "citation", "recovery"]
        )
        self.assertEqual(self.db.advance(*self.second.args()), dict(result, action="duplicate"))
        renewed = self.db.advance(*self.third.args())
        self.assertNotEqual(ticket(result, "citation"), ticket(renewed, "citation"))
        with self.assertRaises(WireError):
            self.db.acknowledge("citation", ticket(result, "citation"), *self.third.args())
        current = ReviewLedger(self.path).advance(*self.fourth.args())
        changed = current["pending"][-1]
        self.assertEqual(
            changed["changes"],
            [
                dict(
                    goal="release.approved",
                    baseline="supported",
                    current="supported",
                    observed=["conflict", "supported"],
                )
            ],
        )
        self.assertEqual(
            (changed["first_epoch"], changed["last_epoch"], changed["updates"]), (2, 4, 2)
        )
        done = self.db.acknowledge("recovery", changed["ticket"], *self.fourth.args())
        self.assertEqual(
            done, dict(current, action="acknowledged", pending=current["pending"][:-1])
        )
        self.assertEqual(
            self.db.acknowledge("recovery", changed["ticket"], *self.fourth.args()),
            dict(done, action="duplicate"),
        )
        reopened = self.db.advance(*self.fifth.args())
        self.assertEqual(reopened["pending"][-1]["first_epoch"], 5)
        self.assertEqual(reopened["pending"][1]["updates"], 3)
        self.assertEqual(
            reopened["pending"][1]["changes"][0]["observed"], ["conflict", "supported"]
        )
        with self.assertRaises(WireError):
            self.db.acknowledge("recovery", changed["ticket"], *self.fifth.args())

    def test_shared_goal_has_separate_baselines_after_lost_acknowledgment_reply(self):
        opened = self.start()
        value = ticket(opened, "release")
        grants = iter([self.second.host] * 6 + [{"grant": "none"}])
        denied = self.db.acknowledge("release", value, grants.__next__, *self.second.args()[1:])
        self.assertEqual(denied, {"action": "deny"})
        self.assertEqual(
            self.db.acknowledge("release", value, *self.second.args())["action"], "duplicate"
        )
        self.db.advance(*self.third.args())
        rows = self.db.advance(*self.fourth.args())["pending"]
        release = next(n for n in rows if n["id"] == "release")
        recovery = next(n for n in rows if n["id"] == "recovery")
        self.assertEqual(release["first_epoch"], 4)
        self.assertEqual(recovery["first_epoch"], 2)
        self.assertEqual(release["changes"][0]["baseline"], "conflict")
        self.assertEqual(recovery["changes"][0]["baseline"], "supported")

    def test_cannot_acknowledge_with_another_note_or_an_earlier_approval(self):
        opened = self.start()
        previous = ticket(opened, "review")
        for name, value in (
            ("citation", previous),
            ("review", "1" * 64),
            ("review", None),
            ("extra", previous),
        ):
            with self.assertRaises(WireError):
                self.db.acknowledge(name, value, *self.second.args())
        with self.assertRaises(WireError):
            self.db.acknowledge("review", previous, *self.first.args())
        self.assertEqual(self.db.pending(*self.second.args()), dict(opened, action="pending"))

    def test_no_implicit_baseline_no_gap_no_reset_no_rollback(self):
        for operation, step in (
            (self.db.advance, self.second),
            (self.db.advance, self.first),
            (self.db.pending, self.first),
            (self.db.enroll, self.second),
        ):
            with self.assertRaises(WireError):
                operation(*step.args())
        self.assertFalse(self.path.exists())
        self.start()
        fork = updated(self.third, epoch=2)
        bad_link = replace(self.second, host=dict(self.second.host, previous="1" * 64))
        for operation, step in (
            (self.db.advance, self.fourth),
            (self.db.enroll, self.first),
            (self.db.advance, fork),
            (self.db.advance, bad_link),
            (self.db.pending, self.first),
            (self.db.pending, self.third),
        ):
            with self.assertRaises(WireError):
                operation(*step.args())
        self.assertEqual(self.db.advance(*self.third.args())["action"], "advanced")

    def test_even_a_fresh_stamp_cannot_shorten_or_replace_the_prior_feed(self):
        self.start()
        samples = self.second.feed["samples"]
        for seq in (samples[:2], [samples[0], None, *samples[2:]]):
            feed = build_feed(case_id=self.second.feed["case"], samples=seq)
            candidate = updated(replace(self.third, feed=feed), expected=feed["digest"])
            with self.assertRaises(WireError):
                self.db.advance(*candidate.args())
        self.assertEqual(self.db.pending(*self.second.args())["epoch"], 2)

    def test_withdrawal_before_each_gate_and_after_commit_discloses_nothing(self):
        for i in range(7):
            db = ReviewLedger(self.root / f"gate{i}")
            db.enroll(*self.first.args())
            authority = Mock(side_effect=[self.second.host] * i + [{"grant": "none"}])
            self.assertEqual(db.advance(authority, *self.second.args()[1:]), {"action": "deny"})
            self.assertEqual(authority.call_count, i + 1)
            self.assertEqual(
                db.advance(*self.second.args())["action"], "duplicate" if i == 6 else "advanced"
            )
        unused = Mock(side_effect=AssertionError("access before authorization"))
        self.assertEqual(
            self.db.pending(lambda: {"grant": "none"}, unused, unused, unused), {"action": "deny"}
        )
        self.assertFalse(self.path.exists())

    def test_authority_is_snapshotted_and_note_membership_pinned(self):
        host = self.first.host

        def mutate():
            host["notes"][1]["goals"].reverse()
            return self.first.feed

        self.assertEqual(
            self.db.enroll(lambda: host, mutate, *self.first.args()[2:]), {"action": "deny"}
        )
        self.assertFalse(self.path.exists())
        self.db.enroll(*self.first.args())
        with self.assertRaises(WireError):
            self.db.advance(*self.second.args())
        notes = host["notes"]
        for items in ([], notes * 2, [dict(id="item", goals=["unknown"])], notes * 17):
            with self.assertRaises(WireError):
                self.db.enroll(lambda items=items: dict(host, notes=items), *self.first.args()[1:])

    def test_prepared_table_accepts_only_approved_pin_and_full_receipt(self):
        self.db.enroll(*self.first.args())
        authority, load, read, receipt = self.second.args()

        def prepare(step):
            table = step.host["approval"]["table"]
            return prepare_table(read(table["artifact"]), table)

        for args in (
            (authority, load, read, lambda: self.first.stamp),
            (authority, load, read, lambda: bytearray(receipt())),
            (authority, load, lambda _: prepare(self.third), receipt),
            (authority, load, lambda _: b"corrupt", receipt),
            (authority, lambda: self.first.feed, read, receipt),
        ):
            with self.assertRaises(WireError):
                self.db.advance(*args)
        self.db.advance(authority, load, lambda _: prepare(self.second), receipt)
        with self.assertRaises(WireError):
            self.db.pending(authority, load, read, lambda: b"")
        with self.assertRaises(OSError):
            self.db.pending(authority, load, Mock(side_effect=OSError), receipt)
        self.assertEqual(self.db.pending(*self.second.args())["epoch"], 2)

    def test_simultaneous_retries_and_independent_acknowledgments_do_not_lose_work(self):
        self.db.enroll(*self.first.args())

        def advance(_):
            return ReviewLedger(self.path).advance(*self.second.args())

        def acknowledge(note):
            return self.db.acknowledge(note["id"], note["ticket"], *self.second.args())["action"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(advance, range(8)))
            self.assertCountEqual([r["action"] for r in results], ["advanced"] + ["duplicate"] * 7)
            rows = results[0]["pending"]
            actions = list(pool.map(acknowledge, rows + rows))
            self.assertCountEqual(actions, ["acknowledged", "duplicate"] * 4)
        self.assertEqual(self.db.pending(*self.second.args())["pending"], [])

    def test_same_case_separate_reviewers_and_subscriptions(self):
        self.start()
        first, second = (updated(step, reviewer="another") for step in (self.first, self.second))
        second.host["previous"] = first.stamp.hex()
        for step in (first, second):
            step.host["notes"] = step.host["notes"][2:3]
        self.db.enroll(*first.args())
        result = self.db.advance(*second.args())
        self.assertEqual([n["id"] for n in result["pending"]], ["citation"])
        with closing(sqlite3.connect(self.path)) as db:
            raw = db.execute("SELECT body FROM review_ledgers WHERE reviewer='another'").fetchone()[
                0
            ]
        self.assertEqual(set(json.loads(raw)["answers"]), {"citation.reusable"})
        for excluded in ("example/paintbox", "jobs", "release.approved", "Lint"):
            self.assertNotIn(excluded, raw)
        with self.assertRaises(WireError):
            self.db.acknowledge("citation", ticket(result, "citation"), *self.second.args())
        self.assertEqual(len(self.db.pending(*self.second.args())["pending"]), 4)

    def test_foreign_files_and_corruption_fail_closed(self):
        for path in ("", ":memory:"):
            with self.assertRaises(WireError):
                ReviewLedger(path)
        other = self.root / "other"
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE unrelated(id)")
        saved = other.read_bytes()
        with self.assertRaises(WireError):
            ReviewLedger(other).enroll(*self.first.args())
        self.assertEqual(other.read_bytes(), saved)
        self.start()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE review_ledgers SET body='{}'")
        for method, step in (
            (self.db.advance, self.third),
            (self.db.pending, self.second),
            (self.db.enroll, self.first),
        ):
            with self.assertRaises(WireError):
                method(*step.args())

    def test_cli_survives_reopening_and_rejects_unbound_acknowledgments(self):
        for pin, raw in self.first.tables.items():
            (self.root / f"{pin}.pwt").write_bytes(raw)
        host, stamp = self.root / "host", self.root / "stamp"

        def call(op, step, *extra, reviewer="release-desk", code=0):
            host.write_text(canonical(step.host))
            stamp.write_bytes(step.stamp)
            cmd = [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "ledger",
                op,
                "-",
                "--case",
                step.feed["case"],
                "--ledger",
                self.path,
                "--stamp",
                stamp,
                "--authority",
                host,
                "--rules",
                self.root,
                "--reviewer",
                reviewer,
                *extra,
            ]
            result = subprocess.run(
                cmd, input=canonical(step.feed).encode(), capture_output=True, timeout=30
            )
            self.assertEqual(result.returncode, code, result.stderr)
            if code == 2:
                self.assertFalse(result.stdout)
                return
            data = json.loads(result.stdout)
            self.assertEqual(result.stdout, (canonical(data) + "\n").encode())
            return data

        self.assertEqual(
            call("enroll", self.first, reviewer="elsewhere", code=1), {"action": "deny"}
        )
        self.assertFalse(self.path.exists())
        call("enroll", self.first, "--ledger", self.path, code=2)
        call("enroll", self.first, "--note", "review", code=2)
        self.assertEqual(call("enroll", self.first)["action"], "enrolled")
        result = call("advance", self.second)
        self.assertEqual(call("pending", self.second), dict(result, action="pending"))
        call("acknowledge", self.second, "--note", "review", code=2)
        args = ["--note", "review", "--ticket", ticket(result, "review")]
        self.assertEqual(call("acknowledge", self.second, *args)["action"], "acknowledged")
        call("advance", self.third)
        call("acknowledge", self.third, *args, code=2)
        self.assertEqual(len(call("pending", self.third)["pending"]), 3)
