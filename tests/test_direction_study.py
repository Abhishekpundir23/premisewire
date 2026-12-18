"""Test pair scoring and the exact order of the serialized evidence without a model."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.direction.corpus import cases
from experiments.direction.predict import encode
from experiments.direction.score import LIMIT, load, outcome, score
from experiments.direction.study import ARMS, MODELS, PACKAGES, fingerprint, record, schedule


class DirectionStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases()
        cls.tasks = schedule(cls.cases)
        cls.archive = dict(
            study=fingerprint(cls.cases),
            model=MODELS["1.7B"],
            packages=PACKAGES,
            predictions=[[t.key, str(t.case.after).lower(), 120, 2, "stop"] for t in cls.tasks],
        )

    def setUp(self):
        self.enterContext(patch("experiments.direction.score.cases", return_value=self.cases))

    def test_only_wire_changes_and_key_order_survives(self):
        self.assertEqual(len(self.tasks), 256)
        self.assertEqual([t.key for t in self.tasks], sorted({t.key for t in self.tasks}))
        self.assertEqual(len({t.text.replace(t.wire, "_") for t in self.tasks}), 1)
        for c in self.cases:
            inputs = {arm: record(c, arm) for arm in ARMS}
            self.assertNotEqual(inputs["named"], inputs["reordered"])
            envelope = {arm: json.loads(raw) for arm, raw in inputs.items()}
            changes = {k: v.pop("change") for k, v in envelope.items()}
            self.assertEqual(changes["pair"], [c.before, c.after])
            self.assertEqual(changes["destination"], dict(after=c.after))
            self.assertEqual(changes["named"], changes["reordered"])
            self.assertEqual(list(changes["named"]), ["before", "after"])
            self.assertEqual(list(changes["reordered"]), ["after", "before"])
            for env in envelope.values():
                self.assertEqual(
                    env, dict(id=c.pair, revision=c.row["cause"]["revision"], field=c.field)
                )

    def test_primary_needs_both_directions_and_orders(self):
        archive = deepcopy(self.archive)
        chosen = sorted(
            {c.pair for c in self.cases if c.field == "status" and c.split == "heldout"}
        )
        broken = [chosen[0], chosen[1], chosen[2]]
        seen = set()
        for t, row in zip(self.tasks, archive["predictions"], strict=True):
            if t.case.pair in broken and (t.case.pair, t.arm) not in seen:
                seen.add((t.case.pair, t.arm))
                if t.arm == "pair" and t.case.pair in broken[:2]:
                    row[1] = str(t.case.before)
                if t.arm == "reordered" and t.case.pair in broken[1:]:
                    row[1] = "not a value"
        result = score(archive, details=True)
        status = result["heldout"]["status"]
        self.assertEqual(status["matched"], dict(both=15, neither=1, named_only=1, pair_only=1))
        self.assertEqual(status["both_orders"], 16)
        self.assertEqual(status["order_flips"], 2)
        self.assertEqual(status["methods"]["named"]["both"], 18)
        self.assertEqual(status["methods"]["pair"]["source"], 2)
        self.assertEqual(status["methods"]["reordered"]["invalid"], 2)
        self.assertEqual(status["methods"]["pair"]["inputs"], 4320)
        self.assertEqual(result["development"]["status"]["both_orders"], 6)
        self.assertEqual(len(result["details"]), 64)

    def test_literal_vocabulary_and_control(self):
        for c in self.cases:
            answer = str(c.after).lower()
            self.assertEqual(outcome(c, " \t" + answer + "\n"), "correct")
            self.assertEqual(outcome(c, str(c.before).lower()), "source")
            for bad in [
                answer.upper(),
                json.dumps(answer),
                "",
                answer + ".",
                answer + "\u00a0",
                "true" if c.field == "status" else "unknown",
            ]:
                self.assertEqual(outcome(c, bad), "invalid")
            if c.field == "status":
                (third,) = {"supported", "refuted", "unknown"} - {c.before, c.after}
                self.assertEqual(outcome(c, third), "other")
        with patch("experiments.direction.study.review_destination", return_value={"after": None}):
            with self.assertRaisesRegex(ValueError, "disagree"):
                record(self.cases[0], "named")

    def test_mirrors_are_separate_from_expiries(self):
        archive = deepcopy(self.archive)
        for t, row in zip(self.tasks, archive["predictions"], strict=True):
            if t.case.counterfactual:
                row[1] = "false"
        report = score(archive)["heldout"]
        self.assertEqual(report["status"]["both_orders"], 18)
        self.assertEqual(report["receipts"]["both_orders"], 0)
        for arm in ARMS:
            self.assertEqual(report["expiries"][arm]["correct"], 6)
            self.assertEqual(report["mirrors"][arm]["source"], 6)

    def test_archives_are_bound_to_the_frozen_prompts(self):
        for k, v in [
            ("study", "old"),
            ("model", {}),
            ("packages", {}),
            ("predictions", []),
            ("extra", True),
        ]:
            with self.assertRaises(ValueError):
                score(self.archive | {k: v})
        for i, v in [
            (0, "wrong"),
            (1, False),
            (2, 257),
            (2, True),
            (3, 13),
            (4, "length"),
            (4, None),
        ]:
            data = deepcopy(self.archive)
            data["predictions"][0][i] = v
            with self.assertRaises(ValueError):
                score(data)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "input"
            for content in [b'{"n":0,"n":1}', b" " * (LIMIT + 1)]:
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    load(path)

        class Tokenizer:
            def encode(self, *args, **kwargs):
                return [0] * 257

        with self.assertRaises(ValueError):
            encode(Tokenizer(), self.tasks)
