"""Score a controlled error pattern without running a model."""

import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.retelling.corpus import cases
from experiments.retelling.predict import encode
from experiments.retelling.score import LIMIT, flags, load, score
from experiments.retelling.study import (
    MODELS,
    PACKAGES,
    fingerprint,
    prompt,
    schedule,
    target,
)
from premisewire import canonical


class RetellingStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = cases()
        cls.tasks = schedule(cls.rows)
        cls.bundle = dict(
            study=fingerprint(cls.rows),
            model=MODELS["1.7B"],
            packages=PACKAGES,
            predictions=[
                [t.key, canonical(target(t.case.expected)), 350, 22, "stop"] for t in cls.tasks
            ],
        )

    def setUp(self):
        self.enterContext(patch("experiments.retelling.score.cases", return_value=self.rows))

    def test_exact_baseline_and_matched_inputs(self):
        group = score(self.bundle, details=True)
        self.assertEqual([t.key for t in self.tasks], sorted({t.key for t in self.tasks}))
        self.assertEqual(len(group["details"]), 64)
        self.assertEqual(group["heldout"]["paired"]["both"], 48)
        self.assertEqual(group["heldout"]["tied"], 12)
        self.assertEqual(group["development"]["direct_exact"], 16)
        self.assertEqual(group["heldout"]["held"], 12)
        for c in self.rows:
            self.assertEqual(
                prompt(c, "mcp").replace(canonical(c.tool), "RECORD"),
                prompt(c, "timeline").replace(canonical(c.timeline), "RECORD"),
            )
            self.assertEqual(prompt(c, "mcp"), prompt(replace(c, expected={}), "mcp"))
            self.assertNotIn(c.split, prompt(c, "timeline"))

    def test_injected_failures_pair_by_case_and_run(self):
        bundle = deepcopy(self.bundle)
        for task, row in zip(self.tasks, bundle["predictions"], strict=True):
            if task.case.split != "heldout":
                continue
            if task.arm == "timeline" and task.case.run == "run-05":
                row[1] = ""
            if task.arm == "mcp" and task.case.run == "run-06":
                row[1] = canonical(dict(event="unsure", revision=None, now="fail"))
        summary = score(bundle)["heldout"]
        self.assertEqual(summary["paired"], dict(both=40, neither=0, timeline_only=4, mcp_only=4))
        self.assertEqual((summary["improved"], summary["worse"], summary["tied"]), (1, 1, 10))
        self.assertEqual(summary["methods"]["timeline"]["invalid"], 4)
        mcp = summary["methods"]["mcp"]
        self.assertEqual(
            (mcp["abstained"], mcp["withheld_detail"], mcp["unsupported_now"]), (4, 1, 4)
        )

    def test_labels_are_separate(self):
        gold = dict(event="failed", revision=2, now="unverified")
        self.assertEqual(flags("prose", gold), ["invalid"])
        for change, flag in [
            ({"revision": None}, "wrong_revision"),
            ({"event": "unsure"}, "abstained"),
            ({"event": "passed"}, "wrong_event"),
            ({"now": "fail"}, "unsupported_now"),
        ]:
            self.assertEqual(flags(canonical(gold | change), gold), [flag])
        held = dict(event="access", revision=None, now="unverified")
        self.assertEqual(
            flags(canonical(gold), held), ["wrong_event", "wrong_revision", "withheld_detail"]
        )

    def test_reject_changed_schedule_or_wrong_checkpoint(self):
        for key, value in [
            ("study", "wrong"),
            ("model", {}),
            ("packages", {}),
            ("extra", 1),
            ("predictions", []),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                score(self.bundle | {key: value})
        for index, value in [
            (0, "bad"),
            (1, False),
            (2, True),
            (2, 769),
            (3, 65),
            (4, "length"),
            (4, None),
        ]:
            data = deepcopy(self.bundle)
            data["predictions"][-1][index] = value
            with self.assertRaises(ValueError):
                score(data)

    def test_bounded_input(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive"
            for data in [b" " * (LIMIT + 1), b'{"k":0,"k":1}']:
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    load(path)

        class Tokenizer:
            def encode(self, text, **kwargs):
                return [0] * 769

        with self.assertRaises(ValueError):
            encode(Tokenizer(), self.tasks)
