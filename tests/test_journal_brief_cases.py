"""Test the trusted release template independently of the brief encoding."""

import unittest
from collections import Counter
from hashlib import sha256

from experiments.journal_brief.cases import cases, template
from premisewire import Watch, canonical, parse, receipt


class ReleaseCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = tuple(cases())
        cls.named = {c.name: c for c in cls.rows}

    def test_inputs_are_fixed_and_each_update_round_trips(self):
        pins = [[c.name, c.goal, c.opening.pin, c.end.pin] for c in self.rows]
        self.assertEqual(
            sha256(canonical(pins).encode()).hexdigest(),
            "fdc201fee7359e21f428cbb07d271bae9067da057bcdd242299f918bc0aa4d3c",
        )
        self.assertEqual(len(self.named), 24)
        self.assertEqual(len({c.opening.pin for c in self.rows}), 4)
        self.assertEqual(len({c.end.pin for c in self.rows}), 24)
        self.assertEqual(
            Counter(c.expected["outcome"] for c in self.rows),
            {"steady": 4, "returned": 8, "evidence": 4, "uncertain": 4, "changed": 4},
        )
        for c in self.rows:
            with self.subTest(c.name):
                self.assertEqual(parse(c.source), (c.policy, c.end.events))
                saved = c.opening.apply(c.end.update(c.opening.pin), target=c.end.pin)
                self.assertEqual(template(c.opening, saved), c.expected)
                self.assertEqual(saved.boundaries, c.end.boundaries)

    def test_same_records_and_receipt_can_mean_three_different_histories(self):
        for desk in ("checkout", "scan", "package", "migration"):
            rows = [self.named[f"{desk}_{key}"] for key in ("steady", "returned", "gap")]
            self.assertEqual(len({r.source for r in rows}), 1)
            self.assertEqual(len({r.end.snapshot for r in rows}), 1)
            for c, verdict in zip(rows, ("no", "yes", "unknown"), strict=True):
                with self.subTest(c.name):
                    start = Watch(c.opening, [c.goal])
                    last, report = start.follow(c.end, target=c.end.pin)
                    self.assertEqual(last.receipt(c.goal), start.receipt(c.goal))
                    self.assertEqual(report["answers"][c.goal]["findings"]["returned"], verdict)
                    self.assertEqual(
                        c.expected["gaps"],
                        [i for i, s in enumerate(report["steps"], 1) if s["kind"] == "gap"],
                    )
                    if verdict != "yes":
                        self.assertIsNone(c.expected["first"])
                        self.assertEqual(c.expected["changes"], [])

    def test_each_citation_matches_active_facts_at_the_two_adjacent_endpoints(self):
        for c in self.rows:
            with self.subTest(c.name):
                expected = c.expected
                previous = receipt(c.policy, c.opening.events, c.goal)
                self.assertEqual(previous["status"], expected["before"])
                self.assertEqual(expected["before"], "supported")
                groups = c.end.boundaries[len(c.opening.boundaries) :]
                self.assertEqual(expected["steps"], len(groups))
                offset = len(c.opening.events)
                changes = []
                for at, group in enumerate(groups, 1):
                    rows = c.end.events[offset : offset + len(group["events"])]
                    offset += len(rows)
                    after = receipt(c.policy, c.end.events[:offset], c.goal)
                    if previous == after:
                        continue
                    old = set(previous["facts"])
                    new = set(after["facts"])
                    retired = {e.value: e.id for e in rows if e.kind == "retract"}
                    changes.append(
                        dict(
                            at=at,
                            kind=group["kind"],
                            change="evidence"
                            if previous["status"] == after["status"]
                            else "verdict",
                            before=previous["status"],
                            after=after["status"],
                            added=sorted(new - old),
                            withdrawn=[dict(id=k, by=retired[k]) for k in sorted(old - new)],
                        )
                    )
                    previous = after
                self.assertEqual(expected["after"], previous["status"])
                self.assertEqual(expected["changes"], changes)
                self.assertEqual(expected["first"], changes[0]["at"] if changes else None)
                verdicts = [x["at"] for x in changes if x["change"] == "verdict"]
                self.assertEqual(expected["first_verdict"], verdicts[0] if verdicts else None)
                self.assertEqual(expected["last_verdict"], verdicts[-1] if verdicts else None)

    def test_renewed_approval_precedes_both_verdict_changes(self):
        positions = set()
        for c in self.rows:
            if not c.name.endswith("_replaced_returned"):
                continue
            with self.subTest(c.name):
                approval, failure, recovery = c.expected["changes"]
                self.assertEqual(approval["added"], ["approval:3"])
                self.assertEqual(approval["withdrawn"], [dict(id="approval:1", by="approval:2")])
                self.assertEqual(
                    [x["after"] for x in (approval, failure, recovery)],
                    ["supported", "refuted", "supported"],
                )
                self.assertEqual(failure["added"], [x["id"] for x in recovery["withdrawn"]])
                positions.add(approval["at"])
        self.assertEqual(positions, {1, 2, 3, 4})
