"""Check both deadlines, transaction boundaries and complete trial coverage."""

import unittest
from collections import Counter
from itertools import pairwise, permutations

from experiments.correction_batch import study
from experiments.correction_batch.runner import METHODS

FROZEN = "88fd83acee63712b1ae9202cdfb0ad5d5438cd6fcee88e1cd473d065faaaa8dd"


def sample(profile="burst", method="batch-all", number=1):
    """Generate 216 synthetic timings without using the measured clock or scorer."""
    waves, spacing, sizes = {
        "paced": (54, 10, [4]),
        "burst": (6, 90, [36]),
        "followup": (6, 90, [28, 8]),
    }[profile]
    calls, passes = [], []
    batch = method.startswith("batch-")
    for wave in range(waves):
        for offset, size in enumerate(sizes):
            due = (wave * spacing + offset * 5) * 1_000_000
            width = 4 if method.endswith("-four") else size
            for i in range(size):
                if i % width == 0:
                    now = due + 10 * i
                    passes.append([now, width])
                caller = (i // (size // 4) + wave + 2 * (number - 1)) % 4
                save = now + 1 + (0 if batch else i % width)
                admit = due + 1000 + i * 10
                calls.append(
                    [caller, due, save, admit, admit + 1, admit + 2, admit + 3, [admit - 1]]
                )
    return dict(
        profile=profile,
        method=method,
        round=number,
        calls=calls,
        passes=passes,
        commits=len(passes) if batch else 216,
        confirmed=216,
        recovered=216,
        full=0,
        busy=0,
        cpu_ns=200,
        rss_bytes=500,
        storage_bytes=8192,
        write_bytes=16384,
    )


class BatchStudyTests(unittest.TestCase):
    def test_replay_drains_and_recovers_every_short_trace(self):
        self.assertEqual(
            study.study(),
            dict(
                study=FROZEN,
                checks=[
                    dict(profile=p, method=m, confirmed=12, recovered=12)
                    for p in ("paced", "burst", "followup")
                    for m in ("serial-all", "batch-all", "batch-four", "serial-four")
                ],
            ),
        )

    def test_each_method_follows_every_other_method_twice_per_profile(self):
        design = list(study.design())
        self.assertEqual(len(design), 96)
        for profile in ("paced", "burst", "followup"):
            pairs = Counter()
            for n in range(1, 9):
                order = [m for p, m, r in design if p == profile and r == n]
                self.assertCountEqual(order, METHODS)
                pairs.update(pairwise(order))
            self.assertEqual(pairs, dict.fromkeys(permutations(METHODS, 2), 2))

    def test_coverage_transactions_and_optional_counters(self):
        runs = [sample(*args) for args in study.design()]
        runs[-1]["write_bytes"] = None
        result = study.summarize(runs)
        self.assertNotIn("write_bytes", result[runs[-1]["profile"]][runs[-1]["method"]]["medians"])
        for profile, batches in (("paced", 54), ("burst", 6), ("followup", 12)):
            group = result[profile]
            for method, count in zip(METHODS, (216, batches, 216, 54), strict=True):
                self.assertEqual(group[method]["totals"]["commits"], count * 8)
                self.assertEqual(group[method]["by_caller"], [432] * 4)
                self.assertEqual(group[method]["medians"]["storage_bytes"], 8192)
        self.assertRaises(ValueError, study.summarize, runs[:-1])
        self.assertRaises(ValueError, study.summarize, runs[::-1])

    def test_save_confirmation_and_followup_deadlines_start_at_intended_arrival(self):
        row = sample("paced", "serial-all", 8)
        for i, call in enumerate(row["calls"][-4:]):
            d = call[1] + 20_000_000
            call[2:] = [
                d - 1 + i,
                d + 4 + i * 10,
                d + 5 + i * 10,
                d + 6 + i * 10,
                d + 7 + i * 10,
                [d + 3 + i * 10],
            ]
        score = study.metrics(row)
        self.assertEqual((score["saved_on_time"], score["on_time"]), (214, 212))
        self.assertEqual((score["p99_save_ns"], score["p99_ns"]), (20_000_000, 20_000_017))
        self.assertEqual(score["first_ns"], 1000)
        row = sample("followup")
        for i, call in enumerate(row["calls"][-2:]):
            call[6] = call[1] + 20_000_000 + i
        score = study.metrics(row)
        self.assertEqual((score["followup_on_time"], score["followup"]), (47, 48))

    def test_invalid_passes_and_partial_saves_are_rejected(self):
        row = sample()
        for change in (
            dict(passes=row["passes"][:-1]),
            dict(passes=[[0, 35], [10, 1]] + row["passes"][1:]),
            dict(method="batch-four"),
            dict(commits=216),
            dict(commits=6.0),
            dict(busy=False),
            dict(busy=1),
            dict(write_bytes=-1),
            dict(storage_bytes=None),
            dict(recovered=215),
            dict(round=9),
        ):
            self.assertRaises(ValueError, study.metrics, dict(row, **change))
        row["calls"][35][2] += 1
        self.assertRaises(ValueError, study.metrics, row)
        row = sample(method="serial-all")
        row["calls"][0][-1] = [2]  # First row saved, but the rest of the pass is outstanding.
        self.assertRaises(ValueError, study.metrics, row)
