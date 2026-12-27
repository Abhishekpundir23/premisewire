"""Guard the offered workload, overload accounting and durable recovery checks."""

import unittest
from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.correction_backlog import study
from experiments.correction_backlog.trace import (
    CALLERS,
    METHODS,
    PROFILES,
    audit,
    prepare,
    submit,
    trace,
)

FROZEN = "c3f4f51c4b352ce7a0d5f541c63fe51a0b690ceca4c9eae416691c090e1bc48e"


def sample():
    calls = []
    for i in range(216):
        due = i // 4 * 10_000_000
        caller = (i % 4 + i // 4) % 4
        calls.append([caller, due, due + 1, due + 100, due + 1000])
    return dict(
        profile="paced",
        method="receiver",
        round=1,
        calls=calls,
        confirmed=216,
        busy=0,
        recovered=216,
        cpu_ns=100,
        rss_bytes=500,
    )


class BacklogTests(unittest.TestCase):
    def test_frozen_replay_uses_all_policies_and_recovers_all_decisions(self):
        report = study.study()
        self.assertEqual(report["study"], FROZEN)
        self.assertEqual(
            report["checks"],
            [
                dict(profile=p, method=m, confirmed=12, busy=0, recovered=12)
                for p in PROFILES
                for m in METHODS
            ],
        )

    def test_offer_counts_and_delays_are_balanced(self):
        design = list(study.design())
        self.assertEqual(len(design), 36)
        orders = {}
        for profile in PROFILES:
            slow = Counter()
            rotations = []
            for number in range(1, 7):
                rotations.append(tuple(m for p, m, n in design if p == profile and n == number))
                offers = trace(profile, number)
                self.assertEqual(Counter(o.caller for o in offers), dict.fromkeys(CALLERS, 54))
                self.assertEqual(
                    [i for i, o in enumerate(offers) if o.delay], list(range(0, 216, 36))
                )
                slow.update(o.caller for o in offers if o.delay)
                work = [o.packet for o in offers]
                self.assertEqual(len(set(work)), 216)
                self.assertEqual(orders.setdefault(number, work), work)
                waves = Counter(o.due for o in offers)
                if profile == "paced":
                    self.assertEqual(waves, {i * 10_000_000: 4 for i in range(54)})
                else:
                    self.assertEqual(waves, {i * 90_000_000: 36 for i in range(6)})
            self.assertEqual(slow, dict.fromkeys(CALLERS, 9))
            self.assertCountEqual(rotations, permutations(METHODS))

    def test_deadline_includes_busy_and_admission_delay(self):
        row = sample()
        row["calls"][0][2:] = [None, None, None]
        row.update(confirmed=215, busy=1)
        row["calls"][1][2:] = [19_000_000, 19_200_000, 20_000_000]
        row["calls"][2][2:] = [20_000_000, 20_000_001, 20_000_002]
        scores = study.metrics(row)
        self.assertEqual(scores["on_time"], 214)
        self.assertEqual(scores["by_caller"], [53, 54, 53, 54])
        self.assertEqual((scores["busy"], scores["late"], scores["caller_gap"]), (1, 1, 1))
        self.assertEqual(
            (scores["p99_wait_ns"], scores["p99_ns"], scores["max_ns"]), (100, 1000, 20_000_002)
        )
        self.assertRaises(ValueError, study.metrics, dict(row, method="direct"))
        self.assertRaises(ValueError, study.metrics, dict(row, recovered=215))
        self.assertRaises(ValueError, study.summarize, [row])
        row["calls"][0][-1] = 10
        self.assertRaises(ValueError, study.metrics, row)

    def test_busy_cannot_hide_excess_pending_or_invalid_timestamps(self):
        for mutation in ([0, 0, 10, 9, 11], [0, 1, 2, 3, 4], [1, 0, 1, 2, 3]):
            row = sample()
            row["calls"][0] = mutation
            self.assertRaises(ValueError, study.metrics, row)
        for callers in ([0], range(4)):
            row = sample()
            for call in row["calls"][:20]:
                if call[0] in callers:
                    call[4] = 100_000_000
            self.assertRaises(ValueError, study.metrics, row)

    def test_busy_must_not_have_an_entry_and_wrong_sequence_fails(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "queue.db"
        offers = trace("paced", 1, short=True)[:2]
        queue = prepare(path, offers)
        first = offers[0]
        receipt = submit(queue, first.packet, first.action())
        self.assertRaises(ValueError, audit, path, offers, [None, None])
        self.assertRaises(ValueError, audit, path, offers, [None, receipt])
        self.assertRaises(ValueError, audit, path, offers, [dict(receipt, sequence=True), None])
        self.assertEqual(
            audit(path, offers, [receipt, None]), dict(confirmed=1, busy=1, recovered=2)
        )
