"""Accounting, isolation of labels and deterministic cross-reader replay."""

import shutil
import subprocess
import unittest
from collections import Counter
from dataclasses import replace

from experiments.correction_expansion import study
from premisewire.protocol import decode

FROZEN = "8192efabb20b213f5adf2260c8c80d98ab423b7525db4d0e99625a59e05dfe6d"


def supported():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.check_output([node, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


class ExpansionReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = study.trials()

    def test_no_labels_in_peer_input_and_correction_only_after_opening(self):
        self.assertEqual(study.fingerprint(), FROZEN)
        t = next(x for x in self.cases if x.gold)
        f = study.fixture(t)
        self.assertEqual(f, study.fixture(replace(t, name="hidden", family="hidden", gold=None)))
        self.assertEqual(
            [a["selection"] for a in f["answers"]], [*decode(f["display"])["choices"], None]
        )
        for case in self.cases:
            original = next(iter(case.eligible.values()))
            self.assertEqual(case.before.events, case.after.events[:-2])
            withdrawn, added = case.after.events[-2:]
            self.assertEqual((withdrawn.kind, withdrawn.value), ("retract", original.id))
            self.assertEqual((added.kind, added.agent), ("assert", case.writer))
            self.assertEqual(added.value.removeprefix("!"), original.value.removeprefix("!"))
            self.assertNotEqual(added.value, original.value)

    def test_exact_costs_on_early_answer_and_forced_expansion(self):
        t = self.cases[0]
        f = study.fixture(t)
        first = decode(f["menu"])["choices"]
        t = replace(t, gold=first[0])
        early = study.measure(t, f)
        forced = study.measure(t, f, force=True)
        ambiguous = study.measure(replace(t, gold=None), f)
        self.assertEqual(early["followups"], 0)
        self.assertEqual(early["append_bytes"], early["replace_bytes"])
        self.assertEqual(early["append_words"], early["replace_words"])
        self.assertEqual(early["local_display_bytes"], 0)
        self.assertEqual(study.movement(["b", "c"], ["c", "a", "b"]), (2, 3))
        repeated = sum(2 + len(t.eligible[key].evidence.split()) for key in first)
        for result in (ambiguous, forced):
            self.assertEqual(result["followups"], 1)
            self.assertEqual(result["replace_words"] - result["append_words"], repeated)
            self.assertEqual(result["append_words"], result["full_first_words"] + 5)
            self.assertEqual(result["local_display_bytes"], len(f["display"].encode()))
            self.assertEqual(
                result["replace_bytes"],
                result["full_first_bytes"] + len((f["menu"] + f["more"]).encode()),
            )
            self.assertEqual(result["local_replace_bytes"] + 1, result["append_bytes"])
        self.assertEqual(
            forced["append_bytes"], len((f["menu"] + f["more"] + f["answers"][0]["reply"]).encode())
        )

    def test_reject_incomplete_or_reordered_peer_outputs(self):
        t = self.cases[0]
        f = study.fixture(t)
        replies = [e["reply"] for e in f["answers"]]
        for response in (
            None,
            dict(display=f["display"] + " ", replies=replies),
            dict(display=f["display"], replies=replies[::-1]),
            dict(display=f["display"], replies=replies[:-1]),
        ):
            with self.assertRaisesRegex(ValueError, "different peer"):
                study.verify(t, f, response, Counter())

    @unittest.skipUnless(supported(), "Node.js 22+ required for expansion replay")
    def test_expansion_replay_matches_frozen_results(self):
        report = study.study()
        self.assertEqual(report["study"], FROZEN)
        self.assertTrue(report["meets_screen"])
        self.assertEqual(
            report["per_reader"],
            dict(
                reordered_displays=32,
                invalid_selections=128,
                stale_expansions=96,
                replies=256,
                still_active=192,
                substitutions=256,
                wrong_stage=512,
                stale_answers=768,
                stale_verifications=768,
            ),
        )
        shared = dict(
            cases=32,
            clear=24,
            append_reinserted=0,
            append_moved=0,
            append_distance=0,
            full_first_words=2208,
            full_first_bytes=11730,
        )
        self.assertEqual(
            report["totals"],
            dict(
                **shared,
                followups=12,
                replace_reinserted=24,
                repeated_words=226,
                replace_moved=23,
                replace_distance=91,
                replace_words=1571,
                append_words=1345,
                replace_bytes=14478,
                local_replace_bytes=11839,
                append_bytes=11851,
                local_display_bytes=2339,
            ),
        )
        self.assertEqual(
            report["forced"],
            dict(
                **shared,
                followups=32,
                replace_reinserted=64,
                repeated_words=647,
                replace_moved=57,
                replace_distance=219,
                replace_words=3015,
                append_words=2368,
                replace_bytes=21857,
                local_replace_bytes=14559,
                append_bytes=14591,
                local_display_bytes=6498,
            ),
        )
        self.assertEqual(set(report["sizes"]), {"3", "5", "8", "12"})
        self.assertEqual(sum(report["sizes"].values(), Counter()), +report["totals"])
