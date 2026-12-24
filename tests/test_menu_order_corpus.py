"""Corpus checks independent of prompt order and the two production verdict checkers."""

import json
import unittest
from collections import Counter, defaultdict
from graphlib import TopologicalSorter

from experiments.menu_order.design import CORPORA, trials


def _derive(trial, active):
    """Evaluate signed facts in dependency order. Ambiguous premises block both polarities."""
    facts = defaultdict(set)
    for (_, atom), sign in active.values():
        facts[atom].add(sign)
    graph = TopologicalSorter()
    rules = defaultdict(list)
    for rule in trial.policy.rules:
        head = rule.head.removeprefix("!")
        graph.add(head, *(x.removeprefix("!") for x in rule.body))
        rules[head].append(rule)
    for head in graph.static_order():
        for rule in rules[head]:
            if all(facts[x.removeprefix("!")] == {x} for x in rule.body):
                facts[head].add(rule.head)
    signs = facts[trial.goal]
    disputed = any(len(facts[h]) == 2 for h in rules if h != trial.goal)
    verdict = {
        (False, False): "unknown",
        (True, False): "supported",
        (False, True): "refuted",
        (True, True): "conflict",
    }
    return verdict[trial.goal in signs, "!" + trial.goal in signs], disputed


class MenuOrderCorpusTest(unittest.TestCase):
    def test_new_policies_cases_and_wording(self):
        old, new = trials("original"), trials("new")
        self.assertTrue({t.policy.name for t in old}.isdisjoint(t.policy.name for t in new))
        self.assertEqual(len({t.name for t in old + new}), len(old) + len(new))
        seen = set()
        for trial in old + new:
            for row in trial.reports:
                text = " ".join(row["text"].casefold().split())
                self.assertTrue(text)
                self.assertNotIn(text, seen)
                seen.add(text)
        self.assertEqual(sum(len(t.reports) for t in new), 265)
        groups = json.loads(CORPORA["new"].read_text(encoding="utf-8"))
        self.assertEqual(len(groups), 3)
        for group in groups:
            counts = Counter(case["expected"] for case in group["cases"])
            self.assertEqual(
                counts, dict.fromkeys(("supported", "refuted", "unknown", "conflict"), 5)
            )

    def test_references_and_signed_derivations(self):
        coverage = defaultdict(Counter)
        intermediate_disputes = 0
        for trial in trials("new"):
            with self.subTest(case=trial.name):
                counts = coverage[trial.policy.name]
                active, seq = {}, Counter()
                for row, label in zip(trial.reports, trial.labels, strict=True):
                    rid, ref, atom = row["id"], row["ref"], row["atom"]
                    writer = rid.partition(":")[0]
                    seq[writer] += 1
                    self.assertEqual(rid, f"{writer}:{seq[writer]}")
                    self.assertIn(atom, trial.policy.sources[writer])
                    key = (writer, atom)
                    if ref is not None:
                        self.assertIn(ref, row["text"])
                        self.assertIn(ref, active)
                        self.assertEqual(active[ref][0], key)
                        counts["reference control"] += label != "withdraw"
                    if label == "withdraw":
                        self.assertIsNotNone(ref)
                        counts["withdrawal"] += 1
                        latest = next(i for i in reversed(active) if active[i][0] == key)
                        counts["older target"] += latest != ref
                        del active[ref]
                    elif label == "unclear":
                        counts["unclear"] += 1
                    else:
                        self.assertIn(label, ("yes", "no"))
                        active[rid] = (key, atom if label == "yes" else "!" + atom)
                entries = active.values()
                counts["writer dispute"] += any(
                    atom_a == atom_b and writer_a != writer_b and sign_a != sign_b
                    for (writer_a, atom_a), sign_a in entries
                    for (writer_b, atom_b), sign_b in entries
                )
                result, disputed = _derive(trial, active)
                self.assertEqual(result, trial.expected)
                intermediate_disputes += disputed
        self.assertGreater(intermediate_disputes, 0)
        self.assertEqual(len(coverage), 3)
        for name, counts in coverage.items():
            for feature in (
                "reference control",
                "withdrawal",
                "older target",
                "unclear",
                "writer dispute",
            ):
                self.assertGreater(counts[feature], 0, (name, feature))
