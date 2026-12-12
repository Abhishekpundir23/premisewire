"""Validate the held-out corpus independently of the prompting and scoring code."""

import json
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from premisewire import evaluate, make_event, parse

_CASES = Path(__file__).resolve().parents[1] / "experiments" / "transfer" / "cases.json"
_STATES = ("supported", "refuted", "unknown", "conflict")


def _replay(policy, goal, reports, *, use_latest=False):
    """Only committed assertions and withdrawals consume a PremiseWire sequence ID."""
    active = {}
    events = []
    for report in reports:
        label = report["gold"]
        writer = report["id"].split(":")[0]
        atom = report["atom"]
        if label == "unclear":
            continue
        if label == "withdraw":
            target = report["ref"]
            if use_latest:
                target = next(
                    key
                    for key in reversed(active)
                    if active[key].agent == writer and active[key].value.removeprefix("!") == atom
                )
            operation, value = "retract", active.pop(target).id
        else:
            operation, value = "assert", ("!" if label == "no" else "") + atom
        event = make_event(policy, events, writer, operation, value, report["text"])
        if operation == "assert":
            active[report["id"]] = event
        events.append(event)
    return evaluate(policy, events, goal)["status"]


class TransferCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = json.loads(_CASES.read_text(encoding="utf-8"))

    def test_distinct_policies_and_balanced_expected_verdicts(self):
        self.assertEqual(len(self.groups), 3)
        names = set()
        case_ids = set()
        texts = set()
        for group in self.groups:
            self.assertEqual(set(group), {"policy", "goal", "questions", "cases"})
            self.assertTrue(group["policy"].endswith("\n"))
            policy, events = parse(group["policy"])
            self.assertFalse(events)
            self.assertNotIn(policy.name, names)
            names.add(policy.name)
            inputs = {a for atoms in policy.sources.values() for a in atoms}
            self.assertEqual(set(group["questions"]), inputs)
            for question in group["questions"].values():
                self.assertTrue(question.strip().endswith("?"))
            goal = group["goal"]
            heads = {rule.head for rule in policy.rules}
            self.assertTrue({goal, "!" + goal} <= heads)
            self.assertTrue(
                any(
                    lit.removeprefix("!") not in inputs
                    for rule in policy.rules
                    if rule.head.removeprefix("!") == goal
                    for lit in rule.body
                )
            )
            counts = Counter(case["expected"] for case in group["cases"])
            self.assertEqual(counts, dict.fromkeys(_STATES, 5))
            for case in group["cases"]:
                self.assertEqual(set(case), {"id", "expected", "reports"})
                self.assertRegex(case["id"], r"^r[0-9]{4}$")
                self.assertNotIn(case["id"], case_ids)
                case_ids.add(case["id"])
                self.assertTrue(case["reports"])
                for report in case["reports"]:
                    self.assertEqual(set(report), {"id", "atom", "text", "gold", "ref"})
                    self.assertNotIn(report["text"], texts)
                    texts.add(report["text"])
        self.assertEqual(len(texts), 227)

    def test_references_and_disagreements(self):
        for group in self.groups:
            policy, _ = parse(group["policy"])
            counts = Counter()
            for case in group["cases"]:
                seq = Counter()
                active = {}
                unclear_writers = set()
                for report in case["reports"]:
                    writer = report["id"].split(":")[0]
                    seq[writer] += 1
                    self.assertEqual(report["id"], f"{writer}:{seq[writer]}")
                    self.assertIn(report["atom"], policy.sources[writer])
                    self.assertTrue(report["text"].strip())
                    label = report["gold"]
                    self.assertIn(label, ("yes", "no", "unclear", "withdraw"))
                    counts[label] += 1
                    ref = report["ref"]
                    if ref is not None:
                        self.assertIn(ref, report["text"])
                        self.assertIn(ref, active)
                        self.assertEqual(ref.split(":")[0], writer)
                        self.assertEqual(active[ref]["atom"], report["atom"])
                        if label != "withdraw":
                            counts["reference_control"] += 1
                    if label == "withdraw":
                        self.assertIsNotNone(ref)
                        if writer in unclear_writers:
                            counts["remapped"] += 1
                        del active[ref]
                    elif label == "unclear":
                        unclear_writers.add(writer)
                    else:
                        active[report["id"]] = report
                by_atom = defaultdict(set)
                for report in active.values():
                    by_atom[report["atom"]].add((report["id"].split(":")[0], report["gold"]))
                for pairs in by_atom.values():
                    if any(w != v and a != b for w, a in pairs for v, b in pairs):
                        counts["disputed"] += 1
            with self.subTest(policy=policy.name):
                self.assertGreaterEqual(counts["unclear"], 5)
                self.assertGreaterEqual(counts["withdraw"], 5)
                self.assertGreaterEqual(counts["disputed"], 2)
                self.assertGreaterEqual(counts["reference_control"], 2)
                self.assertGreaterEqual(counts["remapped"], 1)

    def test_gold_replay_requires_exact_target(self):
        for group in self.groups:
            policy, _ = parse(group["policy"])
            goal = group["goal"]
            changed = []
            for case in group["cases"]:
                with self.subTest(case=case["id"]):
                    reports = case["reports"]
                    verdict = _replay(policy, goal, reports)
                    self.assertEqual(verdict, case["expected"])
                    if _replay(policy, goal, reports, use_latest=True) != verdict:
                        changed.append(case["id"])
            # Replacing the target with the last assertion on that atom
            # changes at least three decisions in every workflow.
            self.assertGreaterEqual(len(changed), 3, policy.name)
