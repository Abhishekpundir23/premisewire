"""Controls for the simulated reading costs and cross-language replay."""

import shutil
import subprocess
import unittest
from collections import Counter
from dataclasses import replace

from experiments.correction_choices import study

FROZEN = "41f4458300f6024b0531e39f8fd6ea21fe6f14f5338105e7d7506d700fd39c2e"


def supported():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.check_output([node, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


class ChoiceReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = study.trials()

    def test_inputs_bound_and_hidden_from_peer(self):
        self.assertEqual(study.fingerprint(), FROZEN)
        t = next(x for x in self.cases if x.gold)
        original = study.fixture(t)
        self.assertEqual(
            original, study.fixture(replace(t, name="hidden", family="hidden", gold=None))
        )
        self.assertEqual(
            set(original),
            {
                "policy",
                "receiver",
                "pin",
                "update",
                "afterPin",
                "afterUpdate",
                "writer",
                "request",
                "screens",
            },
        )
        self.assertEqual([len(s["replies"]) for s in original["screens"]], [7, 4])
        self.assertEqual([len(s["invalid"]) for s in original["screens"]], [3, 6])
        for case in self.cases:
            old = next(iter(case.eligible.values()))
            withdrawal, replacement = case.after.events[-2:]
            self.assertEqual(case.before.events, case.after.events[:-2])
            self.assertEqual((withdrawal.kind, withdrawal.value), ("retract", old.id))
            self.assertEqual(replacement.kind, "assert")
            self.assertEqual(replacement.agent, case.writer)
            self.assertEqual(replacement.value.removeprefix("!"), old.value.removeprefix("!"))
            self.assertNotEqual(replacement.value, old.value)

    def test_measurements_charge_both_screens_on_expansion(self):
        t = self.cases[0]
        ids = list(t.eligible)
        full = dict(choices=ids, more=False)
        short = dict(choices=ids[1:3], more=True)

        def count(keys):
            return sum(2 + len(t.eligible[k].evidence.split()) for k in keys)

        one = count(ids[1:3]) + 5
        two = count(ids) + 3
        for gold in [None, *ids]:
            scores = study.measure(replace(t, gold=gold), full, short)
            expand = gold not in ids[1:3]
            self.assertEqual(scores["followups"], int(expand))
            self.assertEqual(scores["full_words"], two)
            self.assertEqual(scores["short_words"], one + expand * two)
            self.assertEqual(
                scores["short_words_early_none"], one + (expand and gold is not None) * two
            )
            self.assertEqual(scores["full_first_wrong"], int(gold != ids[0]))
            self.assertEqual(scores["short_first_wrong"], int(gold != ids[1]))
            self.assertEqual(scores["final_visible"], int(gold is not None))

    def test_reject_incomplete_or_substituted_peer_outputs(self):
        t = self.cases[0]
        original = study.screen(t, "short")
        menu = original["menu"]
        replies = [r["reply"] for r in original["replies"]]
        for response in [
            None,
            dict(menu=menu + " ", replies=replies),
            dict(menu=menu, replies=replies[::-1]),
            dict(menu=menu, replies=replies[:-1]),
        ]:
            with self.assertRaisesRegex(ValueError, "different peer"):
                study.verify_screen(t, original, response, Counter())

    @unittest.skipUnless(supported(), "Node.js 22+ required for correction replay")
    def test_checked_replay_matches_frozen_results(self):
        report = study.study()
        self.assertEqual(report["study"], FROZEN)
        self.assertEqual(
            report["per_reader"],
            dict(
                menus=96,
                replies=528,
                invalid_selections=432,
                hidden_ids=192,
                substitutions=528,
                stale_answers=1584,
                stale_verifications=1584,
                still_active=324,
            ),
        )
        self.assertEqual(
            report["totals"],
            {
                "cases": 48,
                "clear": 36,
                "clear_followups": 7,
                "final_visible": 36,
                "followups": 19,
                "full_first_wrong": 42,
                "full_visible": 36,
                "full_words": 3102,
                "recent_visible": 12,
                "short_first_wrong": 29,
                "short_visible": 29,
                "short_words": 2470,
                "short_words_early_none": 1706,
            },
        )
        self.assertEqual(report["meets_screen"], False)
        self.assertEqual(sum(report["families"].values(), Counter()), +report["totals"])
