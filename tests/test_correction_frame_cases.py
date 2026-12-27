"""Check the transport fixtures independently of ranking, encoding and delivery."""

import json
import unittest
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from premisewire import canonical

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
SIZES = (3, 5, 9, 13)
WIDTHS = (1, 2, 4, 8, 16, 48)
FAMILIES = ("similar", "repeat", "revision", "indirect")


def cases(study):
    return json.loads((EXPERIMENTS / study / "cases.json").read_bytes())


class CorrectionFrameCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = cases("correction_frames")

    def test_frozen_inputs_and_unicode_coverage(self):
        self.assertEqual(len(self.data), 24)
        self.assertEqual(
            sha256(canonical(self.data).encode()).hexdigest(),
            "3eb36a96f030f4c3c17a496ec241175dedec4bc255239448af9eb7a8ee047747",
        )
        evidence = "".join(text for c in self.data for _, _, text in c["history"])
        for sample in ("café", "बैनर", "北門", "🚃"):
            self.assertIn(sample, evidence)

    def test_new_material(self):
        def phrases(source):
            for case in source:
                yield case["name"]
                yield case["request"].casefold()
                for _, _, evidence in case["history"]:
                    yield evidence.casefold()

        current = list(phrases(self.data))
        self.assertEqual(len(set(current)), len(current))
        for study in ("correction_targets", "correction_choices", "correction_expansion"):
            with self.subTest(prior=study):
                self.assertFalse(set(current).intersection(phrases(cases(study))))

    def replay(self, case):
        self.assertEqual(set(case), {"name", "writer", "history", "request", "family", "gold"})
        self.assertRegex(case["name"], r"^[a-z]+(-[a-z]+)*$")
        writer, gold = case["writer"], case["gold"]
        self.assertRegex(writer, r"^[a-z][a-z0-9_-]{0,47}$")
        self.assertIn(case["family"], FAMILIES)
        self.assertTrue(case["request"].strip())
        self.assertIsInstance(case["history"], list)
        numbers = Counter()
        live = defaultdict(dict)
        withdrawn = set()
        replacements = set()
        for row in case["history"]:
            self.assertIsInstance(row, list)
            self.assertEqual(len(row), 3)
            agent, value, evidence = row
            self.assertRegex(agent, r"^[a-z][a-z0-9_-]{0,47}$")
            self.assertTrue(evidence.strip())
            self.assertLessEqual(len(evidence), 512)
            numbers[agent] += 1
            ref = f"{agent}:{numbers[agent]}"
            if ":" in value:
                self.assertIn(value, live[agent])
                retired = live[agent].pop(value)
                if agent == writer:
                    withdrawn.add(retired)
            else:
                self.assertRegex(value, r"^!?[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*$")
                literal = value.removeprefix("!")
                live[agent][ref] = literal
                if agent == writer and literal in withdrawn:
                    replacements.add(ref)
        self.assertTrue(withdrawn)
        self.assertTrue(any(active for source, active in live.items() if source != writer))
        own = live[writer]
        if gold is not None:
            self.assertIn(gold, own)
        if case["family"] == "repeat":
            counts = Counter(own.values())
            self.assertGreaterEqual(counts[own[gold]] if gold else max(counts.values()), 2)
        if case["family"] == "revision":
            if gold is None:
                self.assertGreaterEqual(len(replacements.intersection(own)), 2)
            else:
                self.assertIn(gold, replacements)
        return list(own)

    def test_balance_and_eligible_labels(self):
        cells, ambiguous, families = Counter(), Counter(), Counter()
        positions = defaultdict(set)
        for case in self.data:
            with self.subTest(case=case["name"]):
                own = self.replay(case)
                size = len(own)
                cells[size, len(case["writer"])] += 1
                families[case["family"]] += 1
                if case["gold"] is None:
                    ambiguous[size] += 1
                else:
                    positions[size].add(own.index(case["gold"]))
        self.assertEqual(cells, {(n, w): 1 for n in SIZES for w in WIDTHS})
        self.assertEqual(ambiguous, dict.fromkeys(SIZES, 2))
        self.assertEqual(families, dict.fromkeys(FAMILIES, 6))
        for size in SIZES:
            self.assertEqual(len(positions[size]), min(4, size))
