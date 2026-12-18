"""Exercise the actual host replay with controlled replies before running a model."""

import json
import unittest
from collections import Counter

from experiments.ref_copy.corpus import cases, desk
from experiments.ref_copy.score import receive, score
from experiments.ref_copy.study import MODELS, PACKAGES, Task, fingerprint, schedule
from premisewire.review_desk import ReviewDesk


class CopyStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = cases()
        cls.tasks = schedule(cls.records)
        cls.study = fingerprint(cls.records)

    def archive(self, reply):
        return dict(
            study=self.study,
            model=MODELS["1.7B"],
            packages=PACKAGES,
            predictions=[[task.key, reply(task), 80, 5, "stop"] for task in self.tasks],
        )

    def test_reproducible_desks_and_balanced_queries(self):
        self.assertEqual(self.study, fingerprint(cases()))
        self.assertEqual(len({task.text for task in self.tasks}), 96)
        self.assertEqual(len({ref for record in self.records for ref in record.refs}), 16)
        self.assertEqual(
            Counter(r.values[0]["after"] for r in self.records if r.split == "heldout"),
            {"supported": 2, "refuted": 2, "unknown": 2},
        )
        for task in self.tasks:
            self.assertIs(task.case.values[1]["after"], False)
            if task.arm != "literal":
                self.assertNotIn('["supported"]', task.text)
                self.assertNotIn("[false]", task.text)
            if task.arm == "alias":
                self.assertNotIn("r1.", task.text)
            self.assertIn(task.payload(task.target), task.text)
            self.assertIn(task.payload(1 - task.target), task.text)

    def test_perfect_replies_include_actual_boolean_and_allow_one_lf(self):
        result = score(self.archive(lambda t: t.payload(t.target) + "\n"), details=True)
        self.assertEqual(len(result["details"]), 96)
        self.assertEqual(
            result["heldout"]["matched"], dict(both=12, ref_only=0, alias_only=0, neither=0)
        )
        for counts in result["heldout"]["methods"].values():
            self.assertEqual((counts["correct"], counts["both"], counts["status"]), (24, 12, 12))

    def test_wrong_entry_or_invalid_reply_never_delivers(self):
        def reply(t):
            return t.payload(1 - t.target) if t.reverse else t.payload(t.target) + "\n\n"

        result = score(self.archive(reply))
        for counts in result["heldout"]["methods"].values():
            self.assertEqual((counts["other"], counts["invalid"], counts["correct"]), (12, 12, 0))
        self.assertEqual(result["heldout"]["matched"]["neither"], 12)

    def test_always_first_gets_half_the_questions_and_no_order_pair(self):
        result = score(self.archive(lambda t: t.payload(int(t.reverse))))
        for counts in result["heldout"]["methods"].values():
            self.assertEqual((counts["correct"], counts["both"]), (12, 0))

    def test_matched_table_keeps_ties_and_asymmetric_wins(self):
        def reply(t):
            if t.arm == "ref" and t.reverse and t.case.block != 2:
                return "[]"
            if t.arm == "alias" and t.case.block == 2:
                return "[]"
            return t.payload(t.target)

        result = score(self.archive(reply))
        self.assertEqual(
            result["heldout"]["matched"], dict(both=0, ref_only=2, alias_only=10, neither=0)
        )

    def test_alias_cannot_be_used_to_get_a_confirmed_value(self):
        with desk(3) as (case, host):
            task = Task(case, 1, True, "alias")
            self.assertIs(receive(task, '["a"]', host)[0]["after"], False)
            (row,) = json.loads(host["pending"].read_bytes())
            ReviewDesk(host["database"]).confirm(
                case_id=host["case_id"],
                reviewer="mira",
                shown=[dict(id=row["id"], ticket=row["ticket"])],
            )
            self.assertIsNone(receive(task, '["a"]', host))

    def test_invalid_archives_rejected(self):
        original = self.archive(lambda t: t.payload(t.target))
        rows = original["predictions"]
        for change in [
            dict(study="0" * 64),
            dict(model="other"),
            dict(packages={}),
            dict(extra=None),
            dict(predictions=rows[::-1]),
            dict(predictions=rows[:-1]),
            dict(predictions=[[rows[0][0], "[]", True, 1, "stop"], *rows[1:]]),
            dict(predictions=[[rows[0][0], "[]", 80, 63, "length"], *rows[1:]]),
        ]:
            with self.assertRaises(ValueError):
                score(original | change)
