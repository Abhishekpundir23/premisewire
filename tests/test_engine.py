"""Forward inference, provenance and independent checks of suggested resolutions."""

import itertools
import random
import unittest
from unittest.mock import patch

from premisewire.engine import evaluate
from premisewire.model import Event, Policy, Rule, WireError


def _facts(*values: str) -> list[Event]:
    # The engine consumes validated events. Chain/transport tests belong to
    # the protocol layer, so this fixture only needs IDs and literal values.
    return [Event("ci", i, "assert", v, "test", "") for i, v in enumerate(values, 1)]


def _policy(*rules: Rule) -> Policy:
    return Policy("case", {"ci": ("a", "b", "c")}, tuple(rules))


class InferenceTest(unittest.TestCase):
    def test_each_input_state_and_its_frontier(self):
        for facts, state, yes, no in (
            ((), "unknown", [["a"]], [["!a"]]),
            (("a",), "supported", [[]], []),
            (("!a",), "refuted", [], [[]]),
            (("a", "!a"), "conflict", [["a"]], [["!a"]]),
        ):
            with self.subTest(facts=facts):
                out = evaluate(_policy(), _facts(*facts), "a")
                self.assertEqual(out["status"], state)
                self.assertEqual(out["frontier"], {"positive": yes, "negative": no})
                self.assertFalse(any(out["frontier_truncated"].values()))
                self.assertEqual(sorted(out["nodes"]), ["a", "b", "c"])

    def test_goal_must_be_a_declared_unsigned_atom(self):
        for goal in ("!a", "d", "", None, []):
            with self.subTest(goal=goal), self.assertRaises(WireError):
                evaluate(_policy(), [], goal)

    def test_conflict_does_not_propagate_as_truth_or_falsehood(self):
        policy = _policy(
            Rule("approve", "ok", ("a",)),
            Rule("deny", "!ok", ("b",)),
            Rule("publish", "ship", ("ok",)),
            Rule("stop", "!ship", ("!ok",)),
        )
        out = evaluate(policy, _facts("a", "b"), "ship")
        self.assertEqual(out["nodes"]["ok"]["status"], "conflict")
        self.assertEqual(out["status"], "unknown")
        self.assertEqual(out["frontier"], {"positive": [], "negative": []})
        self.assertEqual(out["rules"][2]["blocked_by"], ["ok"])
        self.assertEqual(out["rules"][3]["blocked_by"], ["!ok"])

    def test_retraction_removes_only_the_target_support(self):
        policy = _policy(Rule("stop", "!ship", ("!a",)))
        events = _facts("a", "a", "!a")
        events.append(Event("ci", 4, "retract", "ci:1", "invalid", ""))
        blocked = evaluate(policy, events, "ship")
        self.assertEqual(blocked["nodes"]["a"]["positive"], ["ci:2"])
        self.assertEqual(blocked["status"], "unknown")
        events.append(Event("ci", 5, "retract", "ci:2", "invalid", ""))
        verdict = evaluate(policy, iter(events), "ship")
        self.assertEqual(verdict["retracted"], ["ci:1", "ci:2"])
        self.assertEqual(verdict["nodes"]["a"]["negative"], ["ci:3"])
        self.assertEqual(verdict["nodes"]["ship"]["negative"], ["stop"])
        self.assertEqual(verdict["status"], "refuted")
        self.assertEqual(verdict, evaluate(policy, reversed(events), "ship"))

    def test_conjunctions_alternatives_and_provenance(self):
        rules = (
            Rule("long", "done", ("a", "!b", "c")),
            Rule("nested", "done", ("ready", "a")),
            Rule("need", "ready", ("!b",)),
            Rule("alt", "done", ("c",)),
        )
        policy = _policy(*rules)
        start = evaluate(policy, [], "done")
        self.assertEqual(start["frontier"]["positive"], [["c"], ["!b", "a"]])
        self.assertEqual(start["frontier"]["negative"], [])
        events = _facts("a", "!b", "c")
        end = evaluate(policy, events, "done")
        self.assertEqual(end["nodes"]["done"]["positive"], ["alt", "long", "nested"])
        self.assertEqual(end["frontier"]["positive"], [[]])
        self.assertEqual(end, evaluate(_policy(*reversed(rules)), events, "done"))

    def test_cyclic_policy_fails_even_if_goal_is_unrelated(self):
        with self.assertRaises(WireError):
            evaluate(_policy(Rule("bad", "z", ("!z",))), [], "a")


class FrontierTest(unittest.TestCase):
    def test_shared_input_cannot_satisfy_both_signs(self):
        policy = _policy(
            Rule("first", "x", ("a",)),
            Rule("other", "y", ("!a",)),
            Rule("both", "done", ("x", "y")),
        )
        self.assertEqual(evaluate(policy, [], "done")["frontier"]["positive"], [])

    def test_a_firing_rule_alone_is_not_sufficient(self):
        policy = _policy(
            Rule("first", "x", ("a",)),
            Rule("second", "x", ("b",)),
            Rule("third", "!x", ("a",)),
        )
        self.assertEqual(
            evaluate(policy, [], "x")["frontier"], {"positive": [["b"]], "negative": []}
        )

    def test_recheck_possible_side_effects_on_opposing_proofs(self):
        policy = _policy(
            Rule("yes", "x", ("a",)),
            Rule("no", "!x", ("b",)),
            Rule("ship", "done", ("a",)),
            Rule("stop", "!done", ("x",)),
        )
        # 'a' alone fires both final rules. Adding 'b' makes 'x' a conflict,
        # which blocks 'stop'. A monotone positive path search misses this.
        out = evaluate(policy, [], "done")
        self.assertEqual(out["frontier"], {"positive": [["a", "b"]], "negative": []})

    def test_exponential_choices_are_bounded_and_flagged(self):
        # Seven independent disjunctions give 2**7 = 128 minimal resolutions.
        inputs = tuple(f"{side}{i}" for i in range(7) for side in "ab")
        rules = [Rule(f"r{x}", f"x{x[1:]}", (x,)) for x in inputs]
        rules.append(Rule("join", "done", tuple(f"x{i}" for i in range(7))))
        policy = Policy("big", {"ci": inputs}, tuple(rules))
        out = evaluate(policy, [], "done")
        self.assertEqual(out["frontier_truncated"], {"positive": True, "negative": False})
        plans = out["frontier"]["positive"]
        self.assertEqual(len(plans), 64)
        self.assertEqual(len(set(map(tuple, plans))), 64)
        self.assertTrue(all(sorted(x[1:] for x in plan) == list("0123456") for plan in plans))
        permuted = Policy(
            policy.name,
            {"ci": tuple(reversed(inputs))},
            tuple(Rule(r.id, r.head, r.body[::-1]) for r in reversed(rules)),
        )
        self.assertEqual(out, evaluate(permuted, [], "done"))
        self.assertEqual(evaluate(policy, _facts(*inputs), "done")["status"], "supported")

    @patch("premisewire.engine._PAIR_BUDGET", 0)
    def test_budget_never_turns_incomplete_search_into_a_positive_proof(self):
        policy = _policy(
            Rule("test", "done", ("a", "b")),
            Rule("veto", "!done", ("c",)),
        )
        out = evaluate(policy, [], "done")
        self.assertEqual(out["status"], "unknown")
        self.assertTrue(out["frontier_truncated"]["positive"])
        self.assertEqual(out["frontier"]["positive"], [])
        known = evaluate(policy, _facts("a", "b"), "done")
        self.assertEqual(known["status"], "supported")
        self.assertEqual(known["frontier"]["positive"], [[]])
        self.assertFalse(known["frontier_truncated"]["positive"])

    def test_random_dags_against_exhaustive_oracle(self):
        rng = random.Random(274)
        for trial in range(100):
            available = ["a", "b", "c"]
            rules = []
            for atom in ("x", "y", "z"):
                for _ in range(rng.randint(1, 4)):
                    head = rng.choice(["", "!"]) + atom
                    body = tuple(
                        rng.choice(["", "!"]) + name
                        for name in rng.sample(available, rng.randint(1, 3))
                    )
                    rules.append(Rule(f"r{len(rules)}", head, body))
                available.append(atom)
            fixed = rng.choice([(), ("a",), ("!a",), ("a", "!a")])
            with self.subTest(trial=trial):
                out = evaluate(_policy(*rules), _facts(*fixed), "z")
                self.assertFalse(any(out["frontier_truncated"].values()))
                self.assertEqual(out["frontier"], _exhaustive(fixed, rules))


def _exhaustive(fixed, rules):
    """Independent oracle: enumerate all 3^N assignments and replay rules."""
    unresolved = "bc" if len(fixed) == 1 else "abc"
    possible = {"positive": [], "negative": []}
    for signs in itertools.product([None, "", "!"], repeat=len(unresolved)):
        plan = {
            sign + name for name, sign in zip(unresolved, signs, strict=True) if sign is not None
        }
        # Unchanged conflicts and unknowns both satisfy neither literal.
        known = plan.union(fixed if len(fixed) == 1 else ())
        for atom in "xyz":
            heads = {
                rule.head
                for rule in rules
                if rule.head.lstrip("!") == atom and known.issuperset(rule.body)
            }
            if len(heads) == 1:
                known.update(heads)
        if "z" in known:
            possible["positive"].append(plan)
        elif "!z" in known:
            possible["negative"].append(plan)
    return {
        side: sorted(
            (sorted(p) for p in plans if not any(q < p for q in plans)),
            key=lambda p: (len(p), p),
        )
        for side, plans in possible.items()
    }
