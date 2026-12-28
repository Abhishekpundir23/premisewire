"""Check the timing study against hand-built schedules and real restart replays."""

import unittest
from collections import Counter
from copy import deepcopy
from itertools import pairwise, permutations

from experiments.correction_turns import study
from experiments.correction_turns.runner import METHODS, PROFILES, trial

FROZEN = "3eca02ae41abe02e2133ae7ed9b56e1378aa7fedbb95cb9cfb503b5fa644a32c"


def sample(*, advance):
    # All twelve inputs reach storage before the first authorization attempt.
    calls = [None] * 12
    order = (2, 0, 1) if advance else (0, 1, 2)
    for turn, position in enumerate(order):
        for caller in range(4):
            i = (2 * caller, 2 * caller + 1, 8 + caller)[position]
            due = 5_000_000 if i >= 8 else 0
            seq = 4 * turn + caller + 1
            t = 9_000_000 + turn * 8_000_000 + caller * 100
            calls[i] = [caller, due, due + 1, t, t + 2, t + 3, seq, [t - 1], [t + 1]]
    return dict(
        profile="spaced",
        method="one" if advance else "strict",
        round=15,
        calls=calls,
        confirmed=12,
        recovered=12,
        busy=0,
        full=0,
        passes=[[0, 8], [5_000_000, 4]],
        cpu_ns=100,
        storage_bytes=200,
        rss_bytes=None,
        write_bytes=None,
        restart=[],
    )


class TurnStudyTests(unittest.TestCase):
    def test_frozen_replay_and_balanced_method_order(self):
        self.assertEqual(
            study.study(),
            dict(
                study=FROZEN,
                checks=[
                    dict(profile=p, method=m, confirmed=12, recovered=12)
                    for p in PROFILES
                    for m in ("fair", "strict", "two", "one")
                ],
            ),
        )
        design = list(study.design())
        self.assertEqual(len(design), 64)
        for profile in PROFILES:
            transitions = Counter()
            for r in range(15, 19):
                methods = [m for p, m, n in design if p == profile and n == r]
                self.assertCountEqual(methods, METHODS)
                transitions.update(pairwise(methods))
            self.assertEqual(transitions, dict.fromkeys(permutations(METHODS, 2), 1))
        self.assertRaises(ValueError, study.summarize, [])

    def test_deadlines_include_wait_before_admission_and_use_intended_time(self):
        strict = study.metrics(sample(advance=False), short=True)
        one = study.metrics(sample(advance=True), short=True)
        self.assertEqual((strict["earlier"], strict["later"], strict["inversions"]), (8, 0, 0))
        self.assertEqual((one["earlier"], one["later"], one["inversions"]), (4, 4, 8))
        self.assertEqual(one["peak"], 12)
        self.assertEqual(one["worst"], [25_000_003 + 100 * i for i in range(4)])
        self.assertEqual(one["later_wait_ns"], 4_000_148)
        row = sample(advance=True)
        row["calls"][8][5] = 25_000_000
        self.assertEqual(study.metrics(row, short=True)["later"], 4)
        row["calls"][8][5] += 1
        self.assertEqual(study.metrics(row, short=True)["later"], 3)

    def test_scorer_rejects_order_changes_partial_intake_and_false_outcomes(self):
        row = sample(advance=True)
        for change in (
            dict(profile="linked"),
            dict(method="strict"),
            dict(confirmed=11),
            dict(busy=1),
            dict(passes=[[0, 7], [5_000_000, 5]]),
            dict(restart=[1, 2]),
        ):
            self.assertRaises(ValueError, study.metrics, dict(row, **change), short=True)
        for column, bad in ((0, 3), (1, 4), (2, 5_000_002), (6, 2), (7, [0]), (8, [True])):
            changed = deepcopy(row)
            changed["calls"][8][column] = bad
            self.assertRaises(ValueError, study.metrics, changed, short=True)

    def test_interruption_requires_exact_retries_and_all_decisions(self):
        row = trial("restart", "two", 15)
        score = study.metrics(row)
        self.assertIn(score["retries"], range(1, 5))
        self.assertEqual(row["confirmed"], 216)
        self.assertRaises(ValueError, study.metrics, dict(row, restart=[]))
        retried = next(c for c in row["calls"] if len(c[7]) == 2)
        retried[7].pop()
        self.assertRaises(ValueError, study.metrics, row)
