"""Check single-withdrawal counterfactuals against ordinary, validated event replay."""

import itertools
import unittest
from copy import deepcopy

from premisewire import WireError, evaluate, impact, make_event, parse


def _replay(policy, events, goal):
    """Each trial starts from the untouched history, including any earlier retractions."""
    baseline = evaluate(policy, events, goal)
    retired = {event.value for event in events if event.kind == "retract"}
    active = [e for e in events if e.kind == "assert" and e.id not in retired]
    changes = []
    for claim in sorted(active, key=lambda e: e.id):
        withdrawal = make_event(policy, events, claim.agent, "retract", claim.id, "Replay trial")
        after = evaluate(policy, (*events, withdrawal), goal)
        if after["status"] == baseline["status"]:
            continue
        changes.append(
            {
                "id": claim.id,
                "value": claim.value,
                "status": after["status"],
                "changed": sorted(
                    atom
                    for atom, node in baseline["nodes"].items()
                    if node["status"] != after["nodes"][atom]["status"]
                ),
            }
        )
    return {
        "goal": goal,
        "status": baseline["status"],
        "active_count": len(active),
        "changes": changes,
    }


class ImpactTest(unittest.TestCase):
    def check_replay(self, source, goal="ship"):
        policy, history = parse(source)
        events = list(history)
        expected = _replay(policy, history, goal)
        before = deepcopy((policy, events))
        actual = impact(policy, events, goal)
        self.assertEqual((policy, events), before)
        self.assertEqual({key: actual[key] for key in expected}, expected)
        self.assertEqual(impact(policy, iter(events), goal), actual)
        return actual

    def test_conflict_resolution_changes_goal_and_unrelated_branch(self):
        report = self.check_replay(
            """wire 1 case
            source qa tests
            source ci tests
            source monitor uptime
            rule accept ship <- tests
            rule reject !ship <- !tests
            rule report dashboard.green <- tests
            qa:1 + !tests "Failure"
            monitor:1 + uptime "Not on the release path"
            ci:1 + tests "Pass"
            """
        )
        self.assertEqual(report["active_count"], 3)
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(
            report["changes"],
            [
                {"id": "ci:1", "value": "tests", "status": "refuted", "changed": ["ship", "tests"]},
                {
                    "id": "qa:1",
                    "value": "!tests",
                    "status": "supported",
                    "changed": ["dashboard.green", "ship", "tests"],
                },
            ],
        )

    def test_duplicate_support_is_not_individually_critical(self):
        source = """wire 1 duplicates
        source x ok
        source y ok
        rule accept ship <- ok
        x:1 + ok "First"
        y:1 + ok "Second"
        """
        self.assertEqual(self.check_replay(source)["changes"], [])
        opposed = source + 'x:2 + !ok "Disputed"\n'
        conflict = self.check_replay(opposed, goal="ok")
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual([c["id"] for c in conflict["changes"]], ["x:2"])
        resolved = self.check_replay(opposed + 'x:3 - x:1 "Withdraw first"\n')
        self.assertEqual(resolved["active_count"], 2)
        self.assertEqual([c["id"] for c in resolved["changes"]], ["x:2"])

    def test_shared_input_disables_multiple_proofs(self):
        result = self.check_replay(
            """wire 1 shared
            source ops common a b
            rule left x <- common & a
            rule right y <- common & b
            rule one ship <- x
            rule two ship <- y
            ops:1 + common "Shared observation"
            ops:2 + a "One"
            ops:3 + b "Two"
            """
        )
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(result["changes"][0]["changed"], ["common", "ship", "x", "y"])

    def test_lexical_order_and_historical_retractions(self):
        source = """wire 1 ordering
        source a ok signed unrelated
        rule commit ship <- ok & signed
        a:1 + unrelated "Old"
        a:2 + signed "Still active"
        a:3 - a:1 "Withdrawn"
        """
        source += "".join(f'a:{i} + unrelated "Other"\n' for i in range(4, 10))
        result = self.check_replay(source + 'a:10 + ok "Final"\n')
        self.assertEqual(result["active_count"], 8)
        self.assertEqual([c["id"] for c in result["changes"]], ["a:10", "a:2"])

    def test_every_combination_of_three_four_state_inputs(self):
        # The same premise enables one proof and can block another via a conflicting rule.
        source = """wire 1 states
        source x a b c
        rule one ready <- a
        rule two !ready <- b
        rule three ship <- ready & c
        rule four !ship <- !ready
        rule five !ship <- !c
        rule six ship <- !a & b
        """
        for signs in itertools.product([(), ("",), ("!",), ("", "!")], repeat=3):
            with self.subTest(signs=signs):
                values = [
                    sign + atom
                    for atom, choices in zip("abc", signs, strict=True)
                    for sign in choices
                ]
                self.check_replay(
                    source + "".join(f'x:{i} + {v} "Input"\n' for i, v in enumerate(values, 1))
                )

    def test_reject_invalid_goal_and_history(self):
        policy, events = parse('wire 1 example\nsource x a\nx:1 + a "Input"\n')
        with self.assertRaises(WireError):
            impact(policy, events, "!a")
        with self.assertRaises(WireError):
            impact(policy, events * 2, "a")

    def test_full_history_can_still_be_evaluated_without_appending(self):
        # Use an ID that sorts last lexicographically to exercise the highest world bit.
        policy, events = parse(
            "wire 1 full\nsource a noise\nsource z ok\nrule pass ship <- ok\n"
            + "".join(f'a:{i} + noise "Observation"\n' for i in range(1, 2048))
            + 'z:1 + ok "Last"\n'
        )
        report = impact(policy, events, "ship")
        self.assertEqual(report["active_count"], 2048)
        self.assertEqual(report["status"], "supported")
        self.assertEqual(
            report["changes"],
            [{"id": "z:1", "value": "ok", "status": "unknown", "changed": ["ok", "ship"]}],
        )
