"""Check provisional verdicts and stopping decisions against ordinary event replay."""

import itertools
import unittest

from experiments.review.oracle import choice, completions
from premisewire import digest, evaluate, parse, review


class ReviewOracleTest(unittest.TestCase):
    def check_subsets(self, source, goal, rows, count):
        policy, events = parse(source)
        table = completions(policy, events, goal, ((name, atom, name) for name, atom, _ in rows))
        self.assertEqual(len(table), count)
        self.assertEqual(set(table.values()), {"supported", "refuted", "unknown", "conflict"})
        proposal = {
            "format": "premisewire/review/1",
            "digest": digest(policy, events),
            "goal": goal,
            "reports": [
                {"id": name, "atom": atom, "text": name, **choice(label)}
                for name, atom, label in rows
            ],
        }
        names, _, guesses = zip(*rows, strict=True)
        review_id = review(policy, events, proposal)["review_id"]
        current = evaluate(policy, events, goal)["status"]
        # Every subset in any inspection order, including temporary deferrals.
        domains = [(None, "unresolved", *sorted(set(col))) for col in zip(*table, strict=True)]
        for answers in itertools.product(*domains):
            fixed = {i: a for i, a in enumerate(answers) if a not in (None, "unresolved")}
            expected = {
                status
                for key, status in table.items()
                if all(key[i] == label for i, label in fixed.items())
            }
            with self.subTest(answers=answers):
                choices = {names[i]: choice(a) for i, a in enumerate(answers) if a}
                result = review(
                    policy, events, proposal, decisions={"review_id": review_id, "choices": choices}
                )
                mixed = tuple(a or guesses[i] for i, a in enumerate(answers))
                self.assertEqual(result["status"], current)
                self.assertEqual(result["proposed"], table[guesses])
                self.assertEqual(result["preview"], table.get(mixed))
                self.assertEqual(result["mode"], "exact")
                self.assertCountEqual(result["possible"], expected)
                self.assertIs(result["settled"], len(expected) == 1)
                if not expected:  # The fixed choices require an impossible withdrawal.
                    self.assertTrue(result["issues"])
                if len(expected) <= 1:
                    self.assertIsNone(result["next"])
                elif "unresolved" not in answers:
                    self.assertIn(result["next"], set(names) - choices.keys())

    def test_ambiguous_ids_retired_assertions_and_late_withdrawals(self):
        self.check_subsets(
            """wire 1 repeated
            source lab sample
            source qa sample
            lab:1 + !sample "Absent"
            lab:2 + sample "Present"
            qa:1 + sample "Independent check"
            lab:3 - lab:2 "Wrong record"
            """,
            "sample",
            [
                ("lab:1", "sample", "yes"),
                ("qa:1", "sample", "event:qa:1"),
                ("lab:9", "sample", "report:lab:1"),
            ],
            68,
        )

    def test_conflicting_derived_signs_block_both_downstream_paths(self):
        self.check_subsets(
            """wire 1 shared
            source reviewer a b
            source vendor c
            rule ok x <- a
            rule fail !x <- b
            rule win goal <- x & !c
            rule veto !goal <- !x
            rule other goal <- !b
            rule loss !goal <- !a & !c
            vendor:1 + !c "Clear"
            """,
            "goal",
            [("reviewer:1", "a", "yes"), ("vendor:1", "c", "unclear"), ("reviewer:2", "b", "yes")],
            36,
        )

    def test_skipped_report_does_not_shift_a_correction_target(self):
        self.check_subsets(
            """wire 1 skipped
            source depot stock
            """,
            "stock",
            [
                ("depot:1", "stock", "unclear"),
                ("depot:2", "stock", "yes"),
                ("depot:3", "stock", "report:depot:2"),
            ],
            45,
        )
