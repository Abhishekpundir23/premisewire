"""Check cross-snapshot explanations against complete, isolated event replays."""

import itertools
import unittest
from dataclasses import replace

from premisewire import Policy, Rule, WireError, digest, evaluate, parse
from premisewire.transition import explain_transition

_SHARED = """wire 1 example
source writer a b c
rule allow x <- a
rule deny !x <- b
rule normally done <- x & c
rule denied !done <- !x
rule override done <- !b
rule offline !done <- !a & !c
"""


def _snapshot(states):
    literals = [sign + atom for atom, signs in zip("abc", states, strict=True) for sign in signs]
    return parse(
        _SHARED + "".join(f'writer:{i} + {v} "Report"\n' for i, v in enumerate(literals, 1))
    )


def _expected(statuses, before, after):
    """Try all combinations of input changes in order of increasing size."""
    changed = [i for i in range(3) if before[i] != after[i]]
    result = {
        "before": statuses[before],
        "after": statuses[after],
        "changed": ["abc"[i] for i in changed],
        "sets": [],
        "total": 0,
        "minimum": True,
        "truncated": False,
    }
    if statuses[before] == statuses[after]:
        return result
    for size in range(1, len(changed) + 1):
        for subset in itertools.combinations(changed, size):
            trial = tuple(after[i] if i in subset else before[i] for i in range(3))
            if statuses[trial] == statuses[after]:
                result["sets"].append(["abc"[i] for i in subset])
        if result["sets"]:
            result["total"] = len(result["sets"])
            return result
    raise AssertionError("substituting every input should reproduce the new verdict")


class TransitionTest(unittest.TestCase):
    def test_all_4096_transitions_with_negation_and_conflicts(self):
        rows = {
            states: _snapshot(states)
            for states in itertools.product([(), ("",), ("!",), ("", "!")], repeat=3)
        }
        statuses = {key: evaluate(*row, "done")["status"] for key, row in rows.items()}
        self.assertEqual(set(statuses.values()), {"supported", "refuted", "unknown", "conflict"})
        snapshots = {key: digest(*row) for key, row in rows.items()}
        for before, after in itertools.product(rows, repeat=2):
            actual = explain_transition(rows[before], rows[after], "done")
            expected = _expected(statuses, before, after)
            expected.update(before_snapshot=snapshots[before], after_snapshot=snapshots[after])
            self.assertEqual(actual, expected, (before, after))

    def test_joint_correction_and_invariance_to_declaration_order(self):
        first = parse("""wire 1 first
            source ci pass built
            source qa done note
            rule no !ready <- !pass
            rule go ready <- pass & built & done
            ci:1 + !pass "Failed"
            ci:2 + built "Built"
            """)
        second = parse("""wire 1 second
            source qa note done
            source ci built pass
            rule go ready <- done & pass & built
            rule no !ready <- !pass
            ci:1 + pass "Passed"
            qa:1 + note "Unrelated"
            ci:2 + built "Built again"
            qa:2 + done "Complete"
            """)
        expected = dict(
            before_snapshot=digest(*first),
            after_snapshot=digest(*second),
            before="refuted",
            after="supported",
            changed=["done", "note", "pass"],
            sets=[["done", "pass"]],
            total=1,
            minimum=True,
            truncated=False,
        )
        with self.assertRaisesRegex(WireError, "different sessions"):
            explain_transition(first, second, "ready")
        self.assertEqual(
            explain_transition(first, second, "ready", allow_renamed_session=True), expected
        )
        policy, events = second
        reordered = Policy(
            policy.name,
            {"ci": ("pass", "built"), "qa": ("done", "note")},
            (policy.rules[1], Rule("go", "ready", ("pass", "built", "done"))),
        )
        grouped = iter(sorted(events, key=lambda event: event.agent))
        self.assertEqual(
            explain_transition(first, (reordered, grouped), "ready", allow_renamed_session=True),
            expected,
        )
        with self.assertRaisesRegex(WireError, "source permissions and rules"):
            explain_transition(
                first,
                (replace(reordered, rules=reordered.rules[:-1]), ()),
                "ready",
                allow_renamed_session=True,
            )

    def test_direct_goal_tracks_active_signs_and_ignores_replaced_evidence(self):
        source = "wire 1 direct\nsource qa a\n"
        first = parse(source + 'qa:1 + a "Initial"')
        same = parse(source + 'qa:1 + a "New"\nqa:2 + a "Again"\nqa:3 - qa:1 "Withdraw"')
        self.assertEqual(
            explain_transition(first, same, "a"),
            dict(
                before_snapshot=digest(*first),
                after_snapshot=digest(*same),
                before="supported",
                after="supported",
                changed=[],
                sets=[],
                total=0,
                minimum=True,
                truncated=False,
            ),
        )
        dispute = parse(source + 'qa:1 + a "Yes"\nqa:2 + !a "No"')
        result = explain_transition(dispute, parse(source), "a")
        self.assertEqual((result["before"], result["after"]), ("conflict", "unknown"))
        self.assertEqual(result["sets"], [["a"]])

    def test_limits_count_all_ties_and_exclude_irrelevant_inputs(self):
        names = [f"x{i:02d}" for i in range(34)]
        source = "wire 1 ties\nsource x " + " ".join(names) + "\n"
        source += "".join(f"rule r{i} g{i // 4} <- {name}\n" for i, name in enumerate(names[:16]))
        source += "rule done ready <- g0 & g1 & g2 & g3\n"
        source += "rule joint all <- " + " & ".join(names[:16]) + "\n"
        events = "".join(f'x:{i} + {name} "Updated"\n' for i, name in enumerate(names, 1))
        first, second = parse(source), parse(source + events)
        result = explain_transition(first, second, "ready")
        winners = list(itertools.product(*(names[i : i + 4] for i in range(0, 16, 4))))
        self.assertEqual(result["changed"], names)
        self.assertTrue(result["minimum"])
        self.assertTrue(result["truncated"])
        self.assertEqual(result["total"], 256)
        self.assertEqual(result["sets"], [list(w) for w in winners[:8]])
        self.assertEqual(explain_transition(first, second, "all")["sets"], [names[:16]])

        source += "rule alternate ready <- x16\n"
        result = explain_transition(parse(source), parse(source + events), "ready")
        self.assertEqual((result["before"], result["after"]), ("unknown", "supported"))
        self.assertEqual(result["sets"], [names[:17]])
        self.assertFalse(result["minimum"])
        self.assertTrue(result["truncated"])
        self.assertIsNone(result["total"])

    def test_shared_iterator_replays_under_each_policy(self):
        policy, events = parse('wire 1 first\nsource ci passed\nci:1 + passed "Run 1"')
        shared = iter(events)
        snapshot = (policy, shared)
        self.assertEqual(explain_transition(snapshot, snapshot, "passed")["changed"], [])
        shared = iter(events)
        with self.assertRaises(WireError):
            explain_transition((policy, shared), (replace(policy, name="second"), shared), "passed")

    def test_reject_policy_and_history_mismatch_before_comparing(self):
        policy, events = parse(_SHARED + 'writer:1 + a "Yes"')
        valid = (policy, events)
        for invalid in (
            None,
            (policy,),
            (policy, None),
            (policy, ""),
            (policy, events * 2),
            (replace(policy, name="new"), events),
            (replace(policy, name="BAD"), ()),
            (replace(policy, sources={"other": ("a", "b", "c")}), ()),
            (replace(policy, rules=policy.rules[:-1]), ()),
        ):
            for pair in ((valid, invalid), (invalid, valid)):
                with self.assertRaises(WireError):
                    explain_transition(*pair, "done")
        for goal in ("!done", "other", None):
            with self.assertRaises(WireError):
                explain_transition(valid, valid, goal)
