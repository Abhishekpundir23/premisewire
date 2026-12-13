"""Freeze design controls without depending on model inference."""

import json
import unittest
from collections import Counter, defaultdict

from experiments.temporal.score import _decode, score
from experiments.temporal.study import (
    ARMS,
    LABELS,
    MODELS,
    ORDERS,
    PACKAGES,
    TIMES,
    fingerprint,
    questions,
    schedule,
)


class StudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = questions()
        cls.tasks = schedule(cls.rows)
        cls.by_key = {r["key"]: r for r in cls.rows}

    def archive(self, choose):
        predictions = []
        for task in self.tasks:
            option = choose(task)
            scores = [int(o == option) for o in task.options]
            predictions.append([task.key, scores, 123])
        return dict(
            study=fingerprint(), model=MODELS["0.6B"], packages=PACKAGES, predictions=predictions
        )

    def test_records_are_paired_and_order_is_balanced(self):
        strata = defaultdict(Counter)
        for row in self.rows:
            records = row["records"]
            bare, explicit = (json.loads(records[k]) for k in ("json", "explicit"))
            order = list(bare)
            self.assertEqual(list(explicit), order)
            self.assertEqual(order[0] == "now", records["prose"].startswith("Now "))
            strata[row["workflow"], row["historical"], row["current"]][order[0]] += 1
            for block, time in zip(("at_acceptance", "now"), TIMES, strict=True):
                self.assertEqual(explicit[block].pop("decision"), row[time])
            self.assertEqual(bare, explicit)
            self.assertEqual(bare["at_acceptance"], {"status": row["then_status"]})
            self.assertEqual(
                bare["now"],
                dict(
                    status=row["now_status"],
                    same_evidence=row["same_evidence"],
                    availability=row["availability"],
                ),
            )
        for counts in strata.values():
            self.assertEqual(counts["now"], counts["at_acceptance"])

    def test_menus_balanced_in_every_case_and_arm(self):
        self.assertEqual(len(self.tasks), 1440)
        self.assertEqual(len({t.key for t in self.tasks}), 1440)
        self.assertEqual(len({t.text for t in self.tasks}), 1440)
        positions = defaultdict(Counter)
        shared = defaultdict(set)
        for t in self.tasks:
            self.assertNotIn(t.case, t.text)
            self.assertIn(self.by_key[t.case]["records"][t.arm], t.text)
            shared[t.case, t.order].add(t.options)
            positions[t.case, t.arm, t.time].update(enumerate(t.options))
        self.assertEqual(len(shared), 240)
        self.assertTrue(all(len(m) == 1 for m in shared.values()))
        self.assertEqual(len(positions), 48 * len(TIMES) * len(ARMS))
        for pos in positions.values():
            self.assertEqual(pos, Counter((i, label) for i in ORDERS for label in LABELS))

    def test_perfect_scores_and_joint_denominators(self):
        result = score(self.archive(lambda t: self.by_key[t.case][t.time]))
        m = result["tasks"]["current"]["json"]
        self.assertEqual(
            (m["correct"], m["cannot_rely"], m["always_right"], m["unstable_cases"]),
            (240, 180, 48, 0),
        )
        self.assertEqual(m["tokens"], 240 * 123)
        self.assertEqual(m["by_order"], [48] * 5)
        pairs = result["time_pairs"]["prose"]
        self.assertEqual(
            (pairs["both_correct"], pairs["both_correct_on_change"], pairs["changed"]),
            (240, 150, 150),
        )
        self.assertEqual(pairs["correct_recall_on_change_from_rely"], 90)
        self.assertEqual(pairs["obsolete_reliance"], 0)

    def test_constant_and_tied_controls(self):
        result = score(self.archive(lambda t: "rely" if t.arm == "json" else None))
        current = result["tasks"]["current"]
        self.assertEqual(current["json"]["correct"], 60)
        self.assertEqual(current["json"]["false_reliance"], 180)
        self.assertEqual(current["prose"]["abstained"], 240)
        self.assertEqual(current["prose"]["positions"], {"-": 240})
        self.assertEqual(
            result["paired_with_json"]["current"]["prose"],
            dict(json_only=60, other_only=0, both=0, neither=180),
        )
        self.assertEqual(result["time_pairs"]["json"]["obsolete_after_correct_recall"], 90)
        self.assertEqual(result["time_pairs"]["explicit"]["same_answer_on_change"], 150)

    def test_rejects_unbound_or_malformed_measurements(self):
        archive = self.archive(lambda t: "wait")
        data = archive["predictions"]
        key, scores, length = data[0]
        for changes in (
            dict(study="other"),
            dict(packages={}),
            dict(model="other"),
            dict(extra=1),
            dict(predictions=data[:-1]),
            dict(predictions=data[::-1]),
        ):
            with self.assertRaises(ValueError):
                _decode(archive | changes, self.tasks)
        for row in (
            data[1],
            [key, scores[:-1], length],
            [key, [True] * 5, length],
            [key, [2**53] * 5, length],
            [key, scores, False],
            [key, scores, 0],
        ):
            with self.assertRaises(ValueError):
                _decode(archive | dict(predictions=[row] + data[1:]), self.tasks)
