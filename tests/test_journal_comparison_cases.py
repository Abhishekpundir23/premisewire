"""Check the release application's labels and citations without calling the comparator."""

import unittest
from hashlib import sha256

from experiments.journal_comparison.cases import baseline, cases
from experiments.journal_comparison.matrix import orders
from premisewire import Journal, canonical, parse


class ReleasePairCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = tuple(cases())
        cls.gold = {c.name: c.expected for c in cls.pairs}

    def test_fixed_distinct_pairs_and_reopened_histories(self):
        pins = [[c.name, c.left.pin, c.right.pin] for c in self.pairs]
        self.assertEqual(
            sha256(canonical(pins).encode()).hexdigest(),
            "fe03c75f92431f955a869e72571569ff694a0149373324f1963dcd3616066fa0",
        )
        self.assertEqual(len(self.gold), 32)
        self.assertEqual(len({(c.left.pin, c.right.pin) for c in self.pairs}), 32)
        for c in self.pairs:
            with self.subTest(pair=c.name):
                self.assertEqual(c.goal, "release.ready")
                self.assertEqual(c.policy, self.pairs[0].policy)
                reloaded = []
                for source, desk in ((c.left_source, c.left), (c.right_source, c.right)):
                    self.assertEqual(parse(source), (c.policy, desk.events))
                    saved = Journal(c.policy, desk.receiver).apply(desk.update(), target=desk.pin)
                    self.assertEqual(saved.boundaries, desk.boundaries)
                    reloaded.append(saved)
                self.assertEqual(baseline(*reloaded), c.expected)

    def test_matrix_reuses_pins_and_reverses_each_pair(self):
        first, second = self.pairs[:2]
        sample = [first, second, first]
        expected = [
            (left.pin, right.pin)
            for left in (first.left, second.left)
            for right in (first.right, second.right)
        ]
        actual = [(a.pin, b.pin) for a, b in orders(sample)]
        self.assertEqual(actual[::2], expected)
        self.assertEqual(actual[1::2], [(b, a) for a, b in expected])

    def test_same_records_can_hide_a_visible_failure_or_an_unknown_interval(self):
        one = next(c for c in self.pairs if c.name == "visible_recovery")
        self.assertEqual(one.left.events, one.right.events)
        self.assertEqual(one.left.snapshot, one.right.snapshot)
        self.assertEqual(one.expected["publication"]["at"], 2)
        failure = dict(
            at=2,
            kind="commit",
            before="supported",
            after="refuted",
            added=["runner:2", "runner:3"],
            withdrawn=[],
        )
        for key in ("verdict", "evidence"):
            self.assertEqual(
                one.expected[key],
                dict(result="different", first=dict(index=2, left=failure, right=None)),
            )
            opposite = dict(index=2, left=None, right=failure)
            self.assertEqual(self.gold["recovery_swapped"][key]["first"], opposite)
            self.assertEqual(
                self.gold["gap_vs_recovery"][key], dict(result="uncertain", first=opposite)
            )
            for name in ("gap_vs_atomic", "gap_on_both", "unrelated_gap"):
                self.assertEqual(self.gold[name][key], dict(result="uncertain", first=None))
            self.assertEqual(self.gold["gap_closing_failure"][key]["result"], "different")
        self.assertEqual(self.gold["gap_closing_approval"]["evidence"]["result"], "different")
        self.assertEqual(self.gold["gap_closing_approval"]["verdict"]["result"], "uncertain")

    def test_keep_absent_records_separate_from_forks(self):
        both = self.gold["both_missing"]["records"]
        self.assertEqual(both["left_only"], dict(count=1, first="security:1"))
        self.assertEqual(both["right_only"], dict(count=2, first="runner:2"))
        self.assertEqual(both["forks"], dict(count=0, first=None))
        tail = self.gold["numeric_tail"]["records"]
        self.assertEqual(tail["left_only"], dict(count=11, first="monitor:2"))
        for name, count, key in (
            ("forked_proof", 1, "runner:1"),
            ("forked_verdict", 1, "runner:1"),
            ("forked_chain", 5, "runner:1"),
            ("forked_withdrawal", 2, "runner:4"),
            ("gap_with_retired_fork", 3, "reviewer:1"),
        ):
            self.assertEqual(self.gold[name]["records"]["forks"], dict(count=count, first=key))
        self.assertEqual(self.gold["forked_proof"]["evidence"]["first"]["index"], 1)
        self.assertIsNone(self.gold["forked_proof"]["verdict"]["first"])
        self.assertEqual(self.gold["forked_verdict"]["verdict"]["first"]["index"], 1)
        self.assertEqual(self.gold["gap_with_retired_fork"]["evidence"]["result"], "uncertain")

    def test_missing_and_partial_corrections_name_the_right_withdrawals(self):
        missing = self.gold["missing_correction"]
        self.assertEqual(missing["records"]["left_only"], dict(count=2, first="runner:4"))
        last = missing["verdict"]["first"]
        self.assertEqual(last["index"], 3)
        self.assertIsNone(last["right"])
        self.assertEqual(last["left"]["after"], "supported")
        self.assertEqual(
            last["left"]["withdrawn"],
            [dict(id="runner:2", by="runner:4"), dict(id="runner:3", by="runner:5")],
        )
        swapped = self.gold["missing_correction_swapped"]
        self.assertEqual(swapped["verdict"]["first"]["right"], last["left"])
        partial = self.gold["partial_correction"]["verdict"]["first"]
        self.assertEqual(partial["left"]["after"], "conflict")
        self.assertEqual(partial["left"]["withdrawn"], last["left"]["withdrawn"][:1])
        self.assertEqual(partial["right"], last["left"])

    def test_save_numbers_and_change_numbers_are_independent(self):
        slow = self.gold["delayed_failure"]
        self.assertEqual(slow["publication"]["at"], 2)
        for field, ordinal in (("evidence", 3), ("verdict", 2)):
            first = slow[field]["first"]
            self.assertEqual(first["index"], ordinal)
            self.assertEqual((first["left"]["at"], first["right"]["at"]), (4, 5))
            self.assertEqual(
                (first["left"]["after"], first["right"]["after"]), ("refuted", "conflict")
            )
        split = self.gold["approval_split"]["verdict"]["first"]
        self.assertEqual(split["left"]["after"], "unknown")
        self.assertIsNone(split["right"])
        inactive = self.gold["inactive_path"]["evidence"]["first"]
        self.assertEqual(inactive["left"]["added"], ["board:1"])
        active = self.gold["waiver_timing"]["verdict"]["first"]
        self.assertEqual(active["left"]["after"], "conflict")
        self.assertEqual(active["right"]["after"], "refuted")

    def test_monitor_noise_and_cancelled_additions_do_not_create_fact_changes(self):
        same = {
            "identical",
            "delayed_heartbeat",
            "noise_only",
            "numeric_tail",
            "unrelated_fork",
            "missing_cancelled",
            "forked_withdrawal",
            "withdrawal_id",
        }
        self.assertEqual(
            {k for k, row in self.gold.items() if row["evidence"]["result"] == "same"}, same
        )
        self.assertEqual(
            {k for k, row in self.gold.items() if row["verdict"]["result"] == "same"},
            same
            | {
                "forked_proof",
                "forked_chain",
                "order_swapped",
                "opening_grouped",
                "inactive_path",
                "approval_replaced",
            },
        )
