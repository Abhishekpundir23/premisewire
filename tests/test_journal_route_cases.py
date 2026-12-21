"""Lock the held-back inputs independently of the route and its performance."""

import unittest
from collections import Counter
from hashlib import sha256

from experiments.journal_route.cases import cases
from premisewire import Watch, WireError, canonical


class ReviewCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = tuple(cases())

    def test_writers_groups_and_evidence_are_fixed(self):
        pins = [
            [
                x.name,
                x.goal,
                x.opening.pin,
                x.end.pin,
                x.local.pin if x.local else None,
                x.alternate.pin,
            ]
            for x in self.rows
        ]
        self.assertEqual(
            sha256(canonical(pins).encode()).hexdigest(),
            "59d046f56a7b1578947381b594ab98588038d9ff5f1924843cdfea909707e0c5",
        )
        self.assertEqual(len({x.name for x in self.rows}), 18)
        self.assertEqual(
            Counter(x.goal for x in self.rows), {"refund": 6, "publish": 6, "dispatch": 6}
        )
        self.assertEqual(
            {x.name for x in self.rows if x.local is None},
            {"refund_offline", "release_offline"},
        )

    def test_only_the_last_withdrawal_separates_opposite_decisions(self):
        gaps = 0
        for x in self.rows:
            with self.subTest(x.name):
                self.assertTrue(1 <= len(x.opening.events) <= 512)
                self.assertTrue(1 <= len(x.end.events) - len(x.opening.events) <= 64)
                self.assertEqual(x.end.boundaries, x.alternate.boundaries)
                self.assertEqual(x.end.events[:-1], x.alternate.events[:-1])
                watch = Watch(x.opening, [x.goal])
                answers = set()
                for end in (x.end, x.alternate):
                    final = end.events[-1]
                    self.assertEqual(final.kind, "retract")
                    report = watch.follow(end, target=end.pin)[1]
                    answer = report["answers"][x.goal]
                    self.assertEqual(answer["before"], "supported")
                    self.assertEqual(answer["findings"]["conflict"], "yes")
                    answers.add((final.value, answer["after"]))
                owner = x.end.events[-1].agent
                self.assertEqual(answers, {(f"{owner}:1", "refuted"), (f"{owner}:2", "supported")})
                gaps += any(g["kind"] == "gap" for g in x.end.boundaries)
        self.assertEqual(gaps, 4)

    def test_each_second_desk_has_an_advance_compatible_with_both_outcomes(self):
        for x in self.rows:
            if x.local is None:
                continue
            with self.subTest(x.name):
                self.assertNotIn(x.end.events[-1].agent, {e.agent for e in x.local.events})
                request = x.opening.inventory(x.local)
                self.assertNotEqual(request, b"{}")
                frame, suffix = x.end.supply(x.opening, request)
                other_frame, other_suffix = x.alternate.supply(x.opening, request)
                self.assertEqual(frame, other_frame)
                self.assertNotEqual(suffix, other_suffix)
                for end, packet in ((x.end, suffix), (x.alternate, other_suffix)):
                    saved = x.opening.apply_partial(
                        frame, local=x.local, suffix=packet, target=end.pin
                    )
                    self.assertEqual(saved.update(), end.update())
                with self.assertRaises(WireError):
                    x.opening.apply_partial(
                        frame, local=x.local, suffix=other_suffix, target=x.end.pin
                    )

    def test_attachment_can_appear_in_both_known_and_missing_records(self):
        shared = set()
        for x in self.rows:
            if not x.local:
                continue
            ids = {e.id for e in x.local.events}
            updates = x.end.events[len(x.opening.events) :]
            known = {e.evidence for e in updates if e.id in ids}
            missing = {e.evidence for e in updates if e.id not in ids}
            if known & missing:
                shared.add(x.name)
        self.assertEqual(shared, {"refund_copy", "freight_shared"})
