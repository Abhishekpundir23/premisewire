"""Check the frozen histories and labels independently of menus and scoring."""

import json
import unittest
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from premisewire import canonical

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
CASES = EXPERIMENTS / "correction_expansion/cases.json"
WRITERS = ("qa", "release")
FAMILIES = ("similar", "repeat", "revision", "indirect")
SIZES = (3, 5, 8, 12)


class CorrectionExpansionCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads(CASES.read_bytes())

    def test_frozen_conversations(self):
        self.assertEqual(
            sha256(canonical(self.cases).encode()).hexdigest(),
            "2d560a42025a40613a8ce7a9ba2de8ef3a2b8b4028324b11528ae23a5b2fc25a",
        )
        self.assertEqual(len(self.cases), 32)
        for case in self.cases:
            with self.subTest(name=case["name"]):
                self.assertEqual(
                    set(case), {"name", "family", "writer", "history", "request", "gold"}
                )
                self.assertRegex(case["name"], r"^[a-z]+(-[a-z]+)*$")
                self.assertRegex(case["request"], r"^[^@:.!?\n]+[.?!]$")
                self.assertIsInstance(case["history"], list)

    def test_new_material(self):
        def lines(cases):
            for case in cases:
                yield case["name"]
                yield case["request"].casefold()
                for _, _, evidence in case["history"]:
                    yield evidence.casefold()

        current = list(lines(self.cases))
        self.assertEqual(len(current), len(set(current)))
        for study in ("correction_targets", "correction_choices"):
            previous = json.loads((EXPERIMENTS / study / "cases.json").read_bytes())
            self.assertFalse(set(current).intersection(lines(previous)))

    def replay(self, case):
        writer, gold = case["writer"], case["gold"]
        sequence = Counter()
        active = {agent: {} for agent in WRITERS}
        withdrawn = set()
        replacements = set()
        for row in case["history"]:
            self.assertIsInstance(row, list)
            self.assertEqual(len(row), 3)
            agent, value, evidence = row
            self.assertIn(agent, WRITERS)
            self.assertTrue(evidence.strip())
            self.assertNotIn("@", evidence)
            sequence[agent] += 1  # Withdrawals also consume their writer's next number.
            ref = f"{agent}:{sequence[agent]}"
            if ":" in value:
                self.assertIn(value, active[agent])
                key = active[agent].pop(value)
                if agent == writer:
                    withdrawn.add(key)
            else:
                self.assertRegex(value, r"^!?[a-z][a-z0-9_.-]*$")
                key = value.removeprefix("!")
                active[agent][ref] = key
                if agent == writer and key in withdrawn:
                    replacements.add(ref)

        self.assertTrue(withdrawn)
        self.assertTrue(any(active[agent] for agent in WRITERS if agent != writer))
        own = active[writer]
        if gold is not None:
            self.assertIn(gold, own)
        if case["family"] == "repeat":
            counts = Counter(own.values())
            self.assertGreaterEqual(counts[own[gold]] if gold else max(counts.values()), 2)
        if case["family"] == "revision":
            if gold is None:
                self.assertGreaterEqual(len({own[ref] for ref in replacements & own.keys()}), 2)
            else:
                self.assertIn(gold, replacements)
        return list(own)

    def test_balance_and_chronological_positions(self):
        cells, ambiguous, clear = Counter(), Counter(), Counter()
        positions = defaultdict(list)
        for case in self.cases:
            with self.subTest(name=case["name"]):
                own = self.replay(case)
                size, writer, family = len(own), case["writer"], case["family"]
                cells[size, writer, family] += 1
                if case["gold"] is None:
                    ambiguous[writer, family] += 1
                else:
                    clear[size, writer] += 1
                    positions[size].append(own.index(case["gold"]) + 1)
        self.assertEqual(cells, {(s, w, f): 1 for s in SIZES for w in WRITERS for f in FAMILIES})
        self.assertEqual(ambiguous, {(w, f): 1 for w in WRITERS for f in FAMILIES})
        self.assertEqual(clear, {(s, w): 3 for s in SIZES for w in WRITERS})
        self.assertEqual(
            {size: sorted(ranks) for size, ranks in positions.items()},
            {
                3: [1, 1, 2, 2, 3, 3],
                5: [1, 2, 3, 3, 4, 5],
                8: [1, 2, 4, 5, 7, 8],
                12: [1, 3, 5, 8, 10, 12],
            },
        )
