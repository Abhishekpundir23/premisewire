"""Independent checks on the local baseline before comparing it to both readers."""

import unittest
from itertools import product

from experiments.build_review.cases import invalid, pairs, stamp
from experiments.build_review.direct import compare, schedules


def _complete(desk):
    """Assign simultaneous save numbers, then require every observed active set."""
    captures = desk["captures"]
    names = sorted(captures[0]["jobs"])
    cuts = {
        frozenset(k for k in names if sample["jobs"][k]["state"] != "unknown")
        for sample in captures
    }
    final = captures[-1]["jobs"]
    items = [k for k in names if final[k]["state"] != "unknown"]
    traces, answers = set(), set()
    for positions in product(range(len(items)), repeat=len(items)):
        trace = [frozenset()]
        answers_seen = ["unknown"]
        for at in sorted(set(positions)):
            prefix = frozenset(k for k, i in zip(items, positions, strict=True) if i <= at)
            trace.append(prefix)
            answer = "supported" if len(prefix) == len(names) else "unknown"
            if any(final[k]["state"] == "refuted" for k in prefix):
                answer = "refuted"
            if answer != answers_seen[-1]:
                answers_seen.append(answer)
        if not cuts <= set(trace) or (desk["mode"] == "commits" and cuts != set(trace)):
            continue
        traces.add(tuple(trace))
        answers.add(tuple(answers_seen))
    return traces, answers


class BuildStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(pairs())

    def test_frozen_samples(self):
        self.assertEqual(len(self.rows), 273)
        self.assertEqual(
            stamp(self.rows, list(invalid())),
            "6def3a1df3c4a351c78df387e4ce263469369f86d758b0f9e89ae15f5d405c16",
        )

    def test_matrix_baseline_matches_exhaustive_assignment(self):
        count = 0
        for group, name, a, b in self.rows:
            if group != "matrix":
                continue
            count += 1
            with self.subTest(case=name):
                left, x = _complete(a)
                right, y = _complete(b)
                actual = compare(
                    a["captures"],
                    b["captures"],
                    left_commits=a["mode"] == "commits",
                    right_commits=b["mode"] == "commits",
                )
                self.assertEqual(len(x), 1)
                self.assertEqual(len(y), 1)
                self.assertEqual(actual["verdict"], "same" if x == y else "different")
                self.assertEqual(actual["left"], len(left))
                self.assertEqual(actual["right"], len(right))
                self.assertEqual(actual["shared"], len(left & right))
                matches = {s == t for s, t in product(left, right)}
                expected = (
                    "same"
                    if matches == {True}
                    else "different"
                    if matches == {False}
                    else "uncertain"
                )
                self.assertEqual(actual["evidence"], expected)
        self.assertEqual(count, 256)

    def test_caps_and_early_failure(self):
        self.assertEqual([schedules(i) for i in range(6)], [1, 1, 3, 13, 75, 541])
        examples = {name: (a["captures"], b["captures"]) for _, name, a, b in self.rows}
        early = compare(*examples["early_timeout"], right_commits=True)
        self.assertEqual((early["verdict"], early["evidence"]), ("same", "different"))
        conflicting = compare(*examples["incompatible"])
        self.assertEqual(conflicting["shared"], 0)
        overlapping = compare(*examples["different_cuts"])
        self.assertEqual(overlapping["shared"], 1)
        self.assertEqual(overlapping["evidence"], "uncertain")
