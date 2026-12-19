"""Independent counts and counterexamples for the visibility experiment."""

import unittest
from collections import Counter
from hashlib import sha256
from math import factorial, prod
from unittest.mock import patch

from experiments.changes.scenarios import cases
from experiments.visibility import Reference, _check, boundaries, pairs, study
from experiments.visibility.readings import audit
from experiments.visibility.timing import METHODS, _plan, _sweep
from premisewire import canonical


def _meeting():
    ref = Reference(next(case for case in cases() if case[0] == "r3268"))
    start = (ref.events["desk:1"],)
    path = tuple(ref.events[k] for k in ("host:1", "venue:1", "venue:2", "venue:3"))
    return ref, start, path


class VisibilityStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study(details=True)

    def test_original_report_pairs_include_skips_and_invalid_histories_in_denominator(self):
        rows = audit()
        results = {}
        for row in rows:
            summary = row["summary"]
            self.assertEqual(summary["cases"], 60)
            modes = row["publications"]
            results[row["model"], row["order"]] = (
                summary["invalid_or_abstained"],
                modes["individual"]["every_published_verdict"],
                modes["pairs"]["every_published_verdict"],
                modes["final"]["every_published_verdict"],
                modes["pairs"]["correct_end_but_false_support"],
                modes["pairs"]["equal_findings_but_different_verdicts"],
            )
        self.assertEqual(
            results,
            {
                ("0.6B", "primary"): (8, 13, 16, 22, 2, 13),
                ("0.6B", "rotated"): (1, 15, 19, 23, 0, 9),
                ("1.7B", "primary"): (16, 29, 29, 30, 0, 1),
                ("1.7B", "rotated"): (12, 27, 27, 30, 0, 4),
            },
        )

    def test_saved_openings_orders_and_cuts(self):
        rows = self.data["rows"]
        unique = {(r["case"], tuple(r["opening"]), tuple(r["order"])) for r in rows}
        self.assertEqual(len(unique), len(rows))
        openings = Counter((name, start) for name, start, _ in unique)
        self.assertEqual(len(openings), self.data["openings"])
        for name, _, events, _, _ in cases():
            writers = Counter(e.agent for e in events)
            # One prefix length per writer, excluding empty and final.
            saved = [start for key, start in openings if key == name]
            self.assertEqual(len(saved), prod(n + 1 for n in writers.values()) - 2)
            for start in saved:
                remaining = Counter(e.agent for e in events if e.id not in start)
                count = factorial(remaining.total()) // prod(map(factorial, remaining.values()))
                self.assertEqual(openings[name, start], count)
        cuts = sum(2 ** (len(r["order"]) - 1) for r in rows)
        commits = sum((len(r["order"]) + 1) * 2 ** (len(r["order"]) - 1) // 2 for r in rows)
        self.assertEqual(cuts, self.data["partitions"]["trials"])
        self.assertEqual(commits, self.data["partitions"]["commits"])
        self.assertEqual(commits - cuts, self.data["loss"]["assume_commit"]["trials"])

    def test_paired_and_partition_alerts(self):
        self.assertEqual((self.data["cases"], self.data["openings"]), (60, 453))
        pairs = self.data["pairs"]
        self.assertEqual((pairs["trials"], pairs["commits"], pairs["different"]), (1222, 2155, 501))
        self.assertEqual(pairs["alerts"]["returned"], dict(required=33, missed=0, extra=125))
        self.assertEqual(pairs["alerts"]["conflict"], dict(required=617, missed=0, extra=18))
        self.assertEqual(pairs["alerts"]["evidence_only"], dict(required=643, missed=31, extra=418))
        full = self.data["partitions"]
        self.assertEqual((full["trials"], full["commits"], full["different"]), (6594, 16081, 2496))
        self.assertEqual(full["alerts"]["changed"], dict(required=5995, missed=0, extra=65))

    def test_one_lost_boundary(self):
        loss = self.data["loss"]
        shortcut = loss["assume_commit"]
        self.assertEqual((shortcut["trials"], shortcut["different"]), (9487, 3706))
        self.assertEqual(
            shortcut["alerts"]["evidence_only"], dict(required=7763, missed=2898, extra=278)
        )
        for key, answers in loss["answers"].items():
            self.assertEqual(answers["unknown"] + answers["yes"], shortcut["trials"])
            self.assertEqual(
                answers["unconfirmed_positive"] + answers["yes"],
                shortcut["alerts"][key]["required"],
            )
            self.assertLessEqual(answers["unconfirmed_positive"], answers["unknown"])

    def test_canonical_details(self):
        data = (canonical(self.data) + "\n").encode()
        self.assertEqual(len(data), 414051)
        self.assertEqual(
            sha256(data).hexdigest(),
            "42f93efd89e8469e1b104a543e9f3ddacf61aa6e977246941f611fc85ca9a2ef",
        )

    def test_closure_withdrawal_changes_only_the_hypothetical_interior(self):
        ref, start, path = _meeting()
        atomic, log = _check(ref, start, boundaries(pairs(path)))
        self.assertEqual(log[1], log[2])
        self.assertEqual(atomic["steps"][-1]["interior"], ["conflict"])
        self.assertEqual(atomic["findings"]["conflict"], "no")
        groups = tuple((e,) for e in path)
        replay, _ = _check(ref, start, boundaries(groups))
        self.assertEqual(replay["findings"]["conflict"], "yes")
        gap, _ = _check(ref, start, boundaries(groups, lost=3))
        self.assertEqual(
            gap["findings"],
            dict(changed="yes", returned="unknown", conflict="unknown", evidence_only="yes"),
        )

    def test_interiors_include_both_writer_orders(self):
        rows = [
            r
            for r in self.data["rows"]
            if r["case"] == "r3876" and r["opening"] == ["depot:1", "scheduler:1"]
        ]
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["per_event"]["returned"] for r in rows}, {"yes", "no"})
        for row in rows:
            self.assertEqual(row["statuses"], ["supported", "supported"])
            self.assertEqual(row["interior"], [["supported", "unknown"]])
            self.assertEqual(row["paired"]["returned"], "no")
            self.assertEqual(row["paired"]["evidence_only"], "yes")

    def test_bad_interior_fails_even_when_findings_match(self):
        ref, start, path = _meeting()
        bounds = boundaries(pairs(path))
        wrong, _ = ref.report(start, bounds)
        wrong["steps"][-1]["interior"] = []
        with (
            patch("experiments.visibility.trace_visibility", return_value=wrong),
            self.assertRaisesRegex(ValueError, "differs from application"),
        ):
            _check(ref, start, bounds)

    def test_timed_queries_check_their_answers(self):
        plan = _plan(*_meeting())
        for rotation in range(len(METHODS)):
            self.assertEqual(set(_sweep([plan], rotation)), set(METHODS))
        plan[0]["application"] = lambda: ([], {})
        with self.assertRaisesRegex(ValueError, "application log differs"):
            _sweep([plan], 0)
