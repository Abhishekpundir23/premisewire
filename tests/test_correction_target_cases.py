"""Check the frozen labels without consulting a predictor or either target checker."""

import re
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

CASES = Path(__file__).resolve().parents[1] / "experiments/correction_targets/cases.json"
WRITERS = {"qa", "release"}


class CorrectionTargetCasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = decode(CASES.read_bytes())

    def test_frozen_histories_and_labels(self):
        self.assertEqual(
            sha256(canonical(self.cases).encode()).hexdigest(),
            "4efbd239cfef8b6c0d3eb9f9d98eff62b62442404040f47ecb817b34ece4b5ca",
        )
        self.assertEqual(len({c["name"] for c in self.cases}), 60)
        evidence = [e.casefold() for c in self.cases for _, _, e in c["history"]]
        self.assertEqual(len(evidence), len(set(evidence)))
        self.assertFalse(any("@" in e for e in evidence))
        counts = Counter((c["family"], c["writer"], c["gold"] is None) for c in self.cases)
        expected = {}
        for writer in WRITERS:
            for family in ("reference", "similar", "repeat", "revision"):
                expected[family, writer, False] = 5
                expected[family, writer, True] = 1
            expected["ambiguous", writer, True] = 6
        self.assertEqual(counts, expected)

    def test_targets_by_writer_and_assertion_position(self):
        positions = Counter()
        for case in self.cases:
            with self.subTest(case=case["name"]):
                writer, gold = case["writer"], case["gold"]
                seq, own_values = Counter(), Counter()
                active = {}
                assertions = 0
                last_withdrawal = None
                for agent, value, _ in case["history"]:
                    seq[agent] += 1
                    if ":" in value:
                        self.assertIn(value, active)
                        self.assertEqual(active.pop(value)[0], agent)
                        if agent == writer:
                            last_withdrawal = seq[agent]
                    else:
                        assertions += 1
                        active[f"{agent}:{seq[agent]}"] = (agent, assertions)
                        if agent == writer:
                            own_values[value] += 1
                self.assertEqual(set(seq), WRITERS)
                self.assertEqual(assertions, 4)
                own = {key: pos for key, (owner, pos) in active.items() if owner == writer}
                self.assertTrue(own)
                if gold is not None:
                    self.assertIn(gold, own)
                    positions[own[gold]] += 1
                if case["family"] == "reference":
                    match = re.fullmatch(
                        r"[Cc]orrect @((?:qa|release):[1-9]\d*)\.?", case["request"]
                    )
                    self.assertIsNotNone(match)
                    ref = match.group(1)
                    self.assertEqual(gold, ref if ref in own else None)
                else:
                    self.assertNotIn("@", case["request"])
                if case["family"] == "repeat":
                    self.assertEqual(max(own_values.values()), 3)
                if case["family"] == "revision":
                    self.assertIsNotNone(last_withdrawal)
                    if gold is not None:
                        self.assertEqual(gold, f"{writer}:{last_withdrawal + 1}")
        self.assertEqual(positions, {1: 10, 2: 10, 3: 10, 4: 10})
