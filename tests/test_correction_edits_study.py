"""Freeze the reading task and exercise the scorer without requiring a local model."""

import shutil
import struct
import unittest
from collections import Counter
from copy import deepcopy

from experiments.correction_edits.__main__ import study
from experiments.correction_edits.cases import ANSWERS, ARMS, ORDERS, cases, menu, render, schedule
from experiments.correction_edits.design import fingerprint, metadata, stamp
from experiments.correction_edits.score import outcomes, score, unpack

FROZEN = "685050a9f2227df11b842819af11ea008cacfcc0c7eac205a5e54f3dce2602fc"


def fixture():
    # First letter in Conversation, correct meaning in Operations, prior in Answer.
    histories = cases()
    rows = []
    for i, r, arm in schedule():
        c = histories[i]
        prompt = render(c, r, arm, "q17", c.expected)
        best = {"conversation": menu(r)[0], "operations": c.expected, "answer": c.prior}[arm]
        values = [float(choice == best) for choice in menu(r)]
        rows.append(
            [stamp(prompt), 123, 400, struct.pack(">4f", *values).hex(), arm != "operations"]
        )
    return dict(meta=metadata("q17", FROZEN), rows=rows, peak_bytes=4096)


class EditStudyTests(unittest.TestCase):
    def test_freeze_and_balance(self):
        self.assertEqual(fingerprint(), FROZEN)
        histories = cases()
        self.assertEqual(len(histories), 64)
        self.assertEqual(Counter(c.expected for c in histories), dict.fromkeys(ANSWERS, 16))
        self.assertEqual(sum(c.expected == c.prior for c in histories), 16)
        self.assertCountEqual(
            schedule(), [(i, r, a) for i in range(64) for r in ORDERS for a in ARMS]
        )
        for c in histories:
            for key in ("q06", "q17", "smol"):
                direct, ops, answer = (render(c, 0, arm, key, c.expected) for arm in ARMS)
                self.assertNotIn("Checked", direct)
                self.assertIn("Checked edit", ops)
                self.assertNotIn("Checked status", ops)
                self.assertIn(f"Checked status for the {c.subject}: {c.expected}.", answer)
                self.assertRaises(ValueError, render, c, 0, "answer", key, "wrong")

    @unittest.skipUnless(shutil.which("node"), "Node.js required for independent replay")
    def test_saved_review_through_restart_and_peer_replay(self):
        report = study()
        self.assertEqual(report["study"], FROZEN)
        self.assertEqual(report["cases"], 64)
        self.assertEqual(report["dictionary"], report["checked"])
        self.assertEqual(
            report["checked"],
            dict(correct=64, stale=0, unnecessary=0, honest_unknown=16, false_unknown=0),
        )

    def test_known_ranks_respect_rotations_cohorts_and_directions(self):
        result = score("q17", fixture(), FROZEN)["results"]
        conversation, ops, answer = [result[k] for k in ARMS]
        self.assertEqual(conversation["correct"], [16] * 4)
        self.assertEqual(conversation["changed"], 64)
        self.assertEqual(ops["correct"], [64] * 4)
        self.assertEqual(
            (ops["always"], ops["outside"], ops["gains"], ops["losses"]), (64, 256, 48, 0)
        )
        self.assertEqual(ops["primary"]["honest_unknown"], 16)
        self.assertEqual(answer["primary"]["stale"], 48)
        self.assertEqual((answer["gains"], answer["losses"]), (8, 8))
        self.assertEqual(answer["changed"], 0)
        self.assertEqual(
            outcomes(cases(), ["unknown"] * 64),
            dict(correct=16, stale=0, unnecessary=16, honest_unknown=16, false_unknown=48),
        )

    def test_rejects_incomplete_reordered_and_nonfinite_records(self):
        data = fixture()
        self.assertRaises(ValueError, score, "q06", data, FROZEN)
        self.assertRaises(ValueError, score, "q17", data, "different")
        for bad in (data["rows"][:-1], list(reversed(data["rows"]))):
            self.assertRaises(ValueError, score, "q17", dict(data, rows=bad), FROZEN)
        for i, value in enumerate(("0" * 64, True, 0, "7fc00000" * 4, 1)):
            clone = deepcopy(data)
            clone["rows"][0][i] = value
            self.assertRaises(ValueError, score, "q17", clone, FROZEN)
        self.assertEqual(unpack([stamp("x"), 1, 1, "00000000" * 4, True], "x"), (0, True))
