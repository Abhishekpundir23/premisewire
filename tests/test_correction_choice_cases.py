"""Check the synthetic conversations without the experiment's compiler or menus."""

import json
import unittest
from collections import Counter
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "experiments/correction_choices/cases.json"
FAMILIES = ("similar", "repeat", "revision", "indirect")
WRITERS = ("qa", "release")


class CorrectionChoiceCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads(FIXTURE.read_bytes())

    def test_conversations(self):
        self.assertEqual(len(self.cases), 48)
        for key in ("name", "request"):
            self.assertEqual(len({case[key] for case in self.cases}), 48)
        for case in self.cases:
            with self.subTest(name=case["name"]):
                self.assertEqual(
                    set(case), {"name", "family", "writer", "history", "request", "gold"}
                )
                self.assertTrue(case["name"].strip())
                self.assertRegex(case["request"], r"^[^@.!?\n]+[.?!]$")
                self.assertIsInstance(case["history"], list)

    def test_family_balance(self):
        counts = Counter((case["family"], case["writer"]) for case in self.cases)
        self.assertEqual(counts, {(f, w): 6 for f in FAMILIES for w in WRITERS})
        unclear = Counter(case["family"] for case in self.cases if case["gold"] is None)
        self.assertEqual(unclear, {f: 3 for f in FAMILIES})

    def replay(self, case):
        writer = case["writer"]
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
            sequence[agent] += 1  # A withdrawal consumes a number too.
            event_id = f"{agent}:{sequence[agent]}"
            if ":" in value:
                self.assertIn(
                    value, active[agent], "withdrawal must target a live assertion by its author"
                )
                key = active[agent].pop(value)
                if agent == writer:
                    withdrawn.add(key)
            else:
                self.assertRegex(value, r"^!?[a-z][a-z0-9_.-]*$")
                key = value.removeprefix("!")
                active[agent][event_id] = key
                if agent == writer and key in withdrawn:
                    replacements.add(event_id)

        self.assertTrue(withdrawn)
        self.assertTrue(any(active[agent] for agent in WRITERS if agent != writer))
        own = active[writer]
        self.assertEqual(len(own), 6)
        if case["family"] == "repeat":
            self.assertLess(len(set(own.values())), len(own))
        if case["family"] == "revision":
            self.assertTrue(replacements.intersection(own))
            if case["gold"] is not None:
                self.assertIn(case["gold"], replacements)
        return list(own)

    def test_live_targets_by_writer_and_publication_order(self):
        positions = Counter()
        for case in self.cases:
            with self.subTest(name=case["name"]):
                own = self.replay(case)
                if case["gold"] is not None:
                    self.assertIn(case["gold"], own)
                    positions[case["writer"], own.index(case["gold"])] += 1
        self.assertEqual(positions, {(w, i): 3 for w in WRITERS for i in range(6)})
