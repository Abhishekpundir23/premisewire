"""Boundary behavior, honest limits and durability of the read-only question API."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from premisewire import Event, WireError, digest, evaluate, impact, investigate, parse
from premisewire.studio import replay, sample


class InvestigationTest(unittest.TestCase):
    def test_duplicate_reports_and_tie_breaks(self):
        policy, events = parse("""wire 1 corrected
        source one x z
        source two z
        rule yes done <- x & z
        rule no !done <- !x & !z
        one:1 + z "first"
        one:2 + z "second"
        two:1 + !z "dispute"
        """)
        before = deepcopy((policy, events))
        plan = investigate(policy, iter(events), "done")
        self.assertEqual(plan["question"]["atom"], "z")  # prefer disputes on a tie
        question = investigate(policy, events, "z")["question"]
        self.assertEqual(question["positive"], ["one:1", "one:2"])
        self.assertEqual(question["negative"], ["two:1"])
        self.assertEqual(question["withdrawals"], ["two:1"])
        self.assertEqual(
            question["withdrawals"], [c["id"] for c in impact(policy, events, "z")["changes"]]
        )
        held = investigate(policy, events, "z", unavailable=iter(["z"]))
        self.assertTrue(held["stable"])
        self.assertIsNone(held["question"])
        self.assertEqual(held["status"], "conflict")
        self.assertEqual(held["snapshot"], digest(policy, events))
        self.assertEqual((policy, events), before)

    def test_direct_missing_input_and_irrelevant_inputs(self):
        policy, events = parse("wire 1 direct\nsource ops a b c d e f g h i\n")
        plan = investigate(policy, events, "b")
        self.assertEqual(plan["mode"], "exact")
        self.assertEqual(plan["unresolved_count"], 1)
        self.assertEqual(plan["cost"], {"questions": 3, "worlds": 3})
        self.assertEqual(plan["question"]["sources"], ["ops"])
        self.assertEqual(
            plan["question"]["outcomes"],
            {"unchanged": "unknown", "supported": "supported", "refuted": "refuted"},
        )

    def test_invalid_history_goal_and_unavailable(self):
        p, events = parse("wire 1 direct\nsource ops a b\nrule go done <- a")
        for bad in ["a", b"a", {}, None, 2, ["done"], ["b", "b"], ["!b"], ["x"], [[]]]:
            with self.subTest(unavailable=bad), self.assertRaises(WireError):
                investigate(p, events, "done", unavailable=bad)
        for goal in ("!done", [], "other"):
            with self.subTest(goal=goal), self.assertRaises(WireError):
                investigate(p, events, goal)
        with self.assertRaises(WireError):
            investigate(p, [Event("ops", 1, "assert", "a", "Test", "wrong")], "done")

    def test_exact_cutoff_and_bounded_joint_question(self):
        p, events = parse("""wire 1 both
        source ops a b c d e f g h
        rule small done <- a & !b & c & d & e & f & g
        rule large done <- a & !b & c & d & e & f & g & h
        """)
        plan = investigate(p, events, "done")
        self.assertEqual(plan["mode"], "bounded")
        self.assertIsNone(plan["cost"])
        self.assertIs(plan["stable"], False)
        question = plan["question"]
        self.assertEqual(question["atom"], "a")
        self.assertEqual(set(question["outcomes"].values()), {"unknown"})
        self.assertEqual(question["witness"]["given"], ["!b", "c", "d", "e", "f", "g"])
        self.assertEqual(question["witness"]["outcomes"]["supported"], "supported")
        reduced = investigate(p, events, "done", unavailable=["h"])
        self.assertEqual(reduced["mode"], "exact")
        # A conjunction can stop on the first non-matching answer.
        self.assertEqual(
            reduced["cost"], {"worlds": 3**7, "questions": sum(3**n for n in range(1, 8))}
        )

    def test_bounded_fixed_branch_and_possible_dispute(self):
        source = """wire 1 large
        source ops recorded a b c d e f g h
        rule confirmed done <- recorded
        rule other {sign}done <- a & b & c & d & e & f & g & h
        ops:1 + recorded "Observed"
        """
        settled = investigate(*parse(source.format(sign="")), "done")
        self.assertEqual(settled["mode"], "bounded")
        self.assertIs(settled["stable"], True)
        self.assertIsNone(settled["question"])
        disputed = investigate(*parse(source.format(sign="!")), "done")
        self.assertEqual(disputed["status"], "supported")
        self.assertIs(disputed["stable"], False)
        self.assertEqual(disputed["question"]["witness"]["outcomes"]["supported"], "conflict")

    def test_incomplete_search_cannot_claim_stability(self):
        # The opposing proof needs mixed signs. Neither uniform corner nor
        # a one-input variation reaches it. A conflict is possible even
        # though there is no frontier plan for refutation.
        p, events = parse("""wire 1 partial
        source ops known a b c d e f g h
        rule current done <- known
        rule contrary !done <- a & b & c & d & !e & !f & !g & !h
        ops:1 + known "Observed"
        """)
        plan = investigate(p, events, "done")
        self.assertEqual(plan["mode"], "bounded")
        self.assertIs(plan["stable"], False)
        self.assertEqual(plan["question"]["witness"]["outcomes"]["supported"], "conflict")
        with patch("premisewire.engine._PAIR_BUDGET", 0):
            incomplete = investigate(p, events, "done")
        self.assertIsNone(incomplete["stable"])
        self.assertIsNone(incomplete["question"])
        self.assertEqual(evaluate(p, events, "done")["status"], "supported")

    def test_studio_skip_applies_only_to_question(self):
        request = {"source": sample("release"), "step": 4, "goal": "release.ready"}
        before = replay(request)
        held = replay(request | {"unavailable": ["tests.pass"]})
        plan = before["investigation"]
        self.assertEqual(plan["snapshot"], before["digest"])
        self.assertEqual(plan["question"]["atom"], "tests.pass")
        self.assertTrue(held["investigation"]["stable"])
        self.assertEqual(held["status"], "unknown")
        for key in ("digest", "events", "envelope", "nodes", "frontier", "status"):
            self.assertEqual(held[key], before[key])
        self.assertEqual(replay(request), before)
        after = replay(request | {"step": 5})["investigation"]
        self.assertEqual(after["status"], "supported")
        self.assertIsNone(after["question"])
        for names in ("ci", True, {"tests.pass": True}, ["release.ready"]):
            with self.subTest(unavailable=names), self.assertRaises(WireError):
                replay(request | {"unavailable": names})

    def test_delivery_sample_changes_direction_after_correction(self):
        policy, events = parse(sample("delivery"))
        goal = "delivery.verified"
        results = [investigate(policy, events[:i], goal) for i in range(len(events) + 1)]
        self.assertEqual(results[0]["cost"], {"questions": 183, "worlds": 81})
        first = results[0]["question"]
        self.assertEqual(first["atom"], "direct.route")
        self.assertEqual(set(first["outcomes"].values()), {"unknown"})
        self.assertEqual(first["witness"]["given"], ["depot.receipt"])
        self.assertEqual(first["witness"]["outcomes"]["refuted"], "supported")
        self.assertEqual(results[1]["question"]["atom"], "depot.receipt")
        self.assertIsNone(results[2]["question"])
        self.assertEqual(results[2]["status"], "supported")
        self.assertEqual(results[3]["status"], "unknown")
        self.assertEqual(results[3]["question"]["positive"], [])
        skipped = investigate(policy, events[:4], goal, unavailable=["depot.receipt"])
        self.assertEqual(skipped["question"]["atom"], "transfer.logged")
        self.assertEqual(results[-1]["status"], "supported")
        self.assertTrue(results[-1]["stable"])

    def test_bounded_hold_blocks_both_sides_of_unavailable_dispute(self):
        policy, events = parse("""wire 1 blocked
        source left z a b c d e f g h
        source right z
        rule consider done <- z & a & b & c & d
        rule oppose !done <- !z & e & f & g & h
        left:1 + z "Positive"
        right:1 + !z "Negative"
        """)
        before = investigate(policy, events, "done")
        self.assertEqual(before["question"]["atom"], "z")
        held = investigate(policy, events, "done", unavailable=["z"])
        self.assertEqual(held["mode"], "bounded")
        self.assertIs(held["stable"], True)
        self.assertIsNone(held["question"])
        self.assertEqual(held["status"], "unknown")
