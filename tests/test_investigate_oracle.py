"""Cross-check adaptive question choices with ordinary event and rule replay."""

import itertools
import unittest

from premisewire import Policy, Rule, evaluate, investigate, make_event, parse

_ANSWERS = ("unchanged", "supported", "refuted")
_SHARED = """wire 1 shared
source left a b c d ignored
source right a b
rule yes x <- a
rule no !x <- b
rule check y <- !x & c
rule veto !y <- !a & d
rule accept done <- y
rule reject !done <- x & d
left:1 + a "Positive"
right:1 + !a "Negative"
left:2 + a "Additional positive"
right:2 + b "Positive"
left:3 + !b "Negative"
left:4 + c "Wrong build"
left:5 - left:4 "Correction"
"""


def _replay(policy, events, names):
    """Construct each complete answer combination via valid, per-writer events."""
    start = evaluate(policy, events, "done")["nodes"]
    for answers in itertools.product(_ANSWERS, repeat=len(names)):
        history = list(events)
        for atom, answer in zip(names, answers, strict=True):
            if answer == "unchanged":
                continue
            if start[atom]["status"] == "unknown":
                literal = atom if answer == "supported" else "!" + atom
                history.append(make_event(policy, history, "left", "assert", literal, "Observed"))
            else:
                opposite = "negative" if answer == "supported" else "positive"
                for target in start[atom][opposite]:
                    agent = target.split(":")[0]
                    history.append(make_event(policy, history, agent, "retract", target, "Retired"))
        yield answers, (history, evaluate(policy, history, "done")["status"])


def _optimal(rows, remaining):
    """Exhaust all adaptive trees, charging one question per row at each split."""
    if len(set(rows.values())) == 1:
        return 0, set()
    costs = {}
    for i in remaining:
        cost = len(rows)
        for answer in _ANSWERS:
            group = {key: value for key, value in rows.items() if key[i] == answer}
            cost += _optimal(group, remaining - {i})[0]
        costs[i] = cost
    best = min(costs.values())
    return best, {i for i, cost in costs.items() if cost == best}


def _outcomes(rows, current, i):
    return {a: rows[current[:i] + (a,) + current[i + 1 :]] for a in _ANSWERS}


def _withdrawals(policy, history, atom, status):
    retired = {e.value for e in history if e.kind == "retract"}
    changes = []
    for event in history:
        if event.value not in (atom, "!" + atom) or event.id in retired:
            continue
        correction = make_event(policy, history, event.agent, "retract", event.id, "Correction")
        if evaluate(policy, [*history, correction], "done")["status"] != status:
            changes.append(event.id)
    return sorted(changes)


class PlannerOracleTest(unittest.TestCase):
    def check_all_prefixes(self, source, names):
        policy, events = parse(source)
        names = tuple(names)
        table = dict(_replay(policy, events, names))
        # None is unasked. An unchanged answer has the same observed state,
        # but that question can no longer be asked during this investigation.
        for prefix in itertools.product((None, *_ANSWERS), repeat=len(names)):
            with self.subTest(prefix=prefix):
                current = tuple(a or "unchanged" for a in prefix)
                history, status = table[current]
                remaining = {i for i, a in enumerate(prefix) if a is None}
                unavailable = [names[i] for i, a in enumerate(prefix) if a == "unchanged"]
                rows = {
                    key: verdict
                    for key, (_, verdict) in table.items()
                    if all(a is None or key[i] == a for i, a in enumerate(prefix))
                }
                cost, best = _optimal(rows, remaining)
                plan = investigate(policy, history, "done", unavailable=unavailable)
                self.assertEqual(plan["mode"], "exact")
                self.assertEqual(plan["status"], status)
                self.assertEqual(plan["cost"], {"questions": cost, "worlds": len(rows)})
                self.assertIs(plan["stable"], not best)
                if not best:
                    self.assertIsNone(plan["question"])
                    continue
                question = plan["question"]
                self.assertIn(question["atom"], {names[i] for i in best})
                i = names.index(question["atom"])
                self.assertEqual(question["outcomes"], _outcomes(rows, current, i))
                self.assertEqual(
                    question["withdrawals"],
                    _withdrawals(policy, history, names[i], status),
                )

                # The immediate outcomes may agree. The witness must exhibit
                # different verdicts in a context of still-available answers.
                witness = question["witness"]
                context = list(current)
                unused = remaining - {i}
                for literal in witness["given"]:
                    j = names.index(literal.removeprefix("!"))
                    self.assertIn(j, unused)
                    unused.remove(j)
                    context[j] = "refuted" if literal.startswith("!") else "supported"
                expected = _outcomes(rows, tuple(context), i)
                self.assertEqual(witness["outcomes"], expected)
                self.assertGreater(len(set(expected.values())), 1)
                shortest = min(
                    sum(key[j] != "unchanged" for j in remaining - {i})
                    for key in rows
                    if len(set(_outcomes(rows, key, i).values())) > 1
                )
                self.assertEqual(len(witness["given"]), shortest)

    def test_shared_inputs_negated_derived_conflicts_and_retractions(self):
        self.check_all_prefixes(_SHARED, "abcd")

    def test_only_unknown_and_conflict_are_reachable(self):
        self.check_all_prefixes(
            """wire 1 collision
            source left a b
            rule yes done <- a & !b
            rule no !done <- !b & a
            """,
            "ab",
        )

    def test_stable_when_both_paths_require_incompatible_answers(self):
        self.check_all_prefixes(
            """wire 1 blocked
            source left a b c
            rule first x <- a & b
            rule second y <- !a & c
            rule join done <- x & y
            """,
            "abc",
        )

    def test_existing_support_can_be_disputed_by_new_evidence(self):
        self.check_all_prefixes(
            """wire 1 dispute
            source left a b c known
            rule established done <- known
            rule dispute !done <- a & c
            rule other !done <- b & c
            left:1 + known "On file"
            """,
            "abc",
        )

    def test_choice_is_invariant_to_declaration_and_concurrent_writer_order(self):
        policy, events = parse(_SHARED)
        reordered = Policy(
            policy.name,
            {k: v[::-1] for k, v in reversed(policy.sources.items())},
            tuple(Rule(r.id, r.head, r.body[::-1]) for r in reversed(policy.rules)),
        )
        grouped = sorted(events, key=lambda event: event.agent)
        self.assertEqual(
            investigate(policy, events, "done"), investigate(reordered, grouped, "done")
        )
