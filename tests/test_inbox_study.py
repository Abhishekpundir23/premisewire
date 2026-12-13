"""Check the inbox experiment, including the ability to notice a stale write."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.inbox import _BEFORE, _REVIEW, _SOURCE, _audit, _observe, benchmark
from experiments.network import _render
from premisewire import ReplyInbox, issue_reply, verify_reply


class InboxStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(rounds=1)

    def test_exact_delivery_parity_on_all_late_and_unavailable_cases(self):
        self.assertEqual(
            self.report["late"],
            dict(current=210, current_changed_snapshot=185, stale=240, stale_same_action=93),
        )
        self.assertEqual(
            self.report["outage"], dict(current=50, current_changed_snapshot=50, blocked=50)
        )

    def test_all_three_serial_orders_and_one_race_per_scenario(self):
        for name, trials in (("ordered", 12), ("simultaneous", 4)):
            self.assertEqual(
                self.report[name],
                dict(
                    trials=trials,
                    duplicate_completions=0,
                    lost_requests=0,
                    unnecessary_retries=0,
                    stale_records=0,
                    blocked_records=0,
                    wrong_checkpoint=0,
                    wrong_outcomes=0,
                    wrong_transaction=0,
                    wrong_reordered_retry=0,
                ),
            )

    def test_database_observer_catches_rewrites_even_when_the_final_row_looks_right(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "local.db"
            box = ReplyInbox(path)
            box.publish(_SOURCE, expected_revision=0)
            box.register(_BEFORE, _SOURCE, "coord", request="old")
            _observe(path)
            wire = issue_reply(_BEFORE, _SOURCE, "coord", request="old")
            original = box.deliver(wire, request="old")["completion"]
            tip = _render(_REVIEW | {"build": (*_REVIEW["build"], 3, "built")})
            oracle = {1: original["delivery"]}
            for revision, missing in ((2, ()), (3, ("build",))):
                box.publish(tip, expected_revision=revision - 1, unavailable=missing)
                oracle[revision] = verify_reply(
                    wire,
                    "coord",
                    request="old",
                    before=_BEFORE,
                    reviewed=_SOURCE,
                    latest=tip,
                    unavailable=missing,
                )
                # Simulate writing the same old approval under a different head.
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("UPDATE requests SET completion=completion WHERE request='old'")
            self.assertEqual(box.status("old")["completion"], original)
            self.assertEqual(
                _audit(path, oracle, original),
                dict(
                    duplicate_completions=2, stale_records=1, blocked_records=1, wrong_transaction=1
                ),
            )

    def test_source_history_is_shared_and_small_inputs_favor_replay(self):
        short, long = (self.report["cost"][key] for key in ("0", "256"))
        self.assertNotIn("median_us_per_batch", short)
        self.assertNotIn("median_us_per_batch", long)
        a, b = short["bytes"], long["bytes"]
        self.assertEqual(a["requests"], b["requests"])
        self.assertEqual(a["request_map"], b["request_map"])
        self.assertEqual(a["shared_sources"], 2590)
        self.assertEqual(b["shared_sources"], 30390)
        self.assertLess(a["shared_sources"] + a["request_map"], a["checkpoint"] + a["requests"])
        self.assertGreater(b["shared_sources"] + b["request_map"], b["checkpoint"] + b["requests"])
