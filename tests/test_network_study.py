"""Independent counts and controls for the release correction study."""

import unittest
from unittest.mock import patch

from experiments.network import _BUILD, _cases, _measure, _render, _replay, benchmark
from premisewire import trace_network


class NetworkStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark()

    def test_available_pairs_cover_distinct_histories(self):
        data = self.results["available"]
        pairs = {(_render(a), _render(b)) for a, b in _cases(())}
        self.assertEqual(len(pairs), 7 * 4 * 3 * 2)
        self.assertEqual(data["cases"]["pairs"], len(pairs))
        self.assertEqual(data["cases"]["decisions"], len(pairs) * 5)
        self.assertEqual(data["cases"]["affected"], len(pairs) - 3 * 2)
        # Changed decisions by node. A release needs a supported build and
        # unchanged signature. The coordinator then also has QA support.
        build = 3 * 4 * 3 * 2
        qa = (4 + 2 * 2) * 3 * 2  # Failure or inconclusive build without backup.
        release = len(pairs) - 4 * 4 * 2
        docs = len(pairs) // 2
        changed = build + qa + 2 * release + docs
        self.assertEqual(data["outcomes"]["changed"], changed)
        self.assertEqual(data["outcomes"]["renew"], 136)
        self.assertEqual(data["cases"]["coordinator_renew"], 20)
        self.assertEqual(data["cases"]["unchanged_support"], 136)
        self.assertEqual(data["cases"]["disputed"], 36)
        self.assertEqual(data["cases"]["unknown"], 260)

    def test_partial_snapshots_block_each_descendant_once(self):
        data = self.results["outages"]
        # Withhold each participant's new events while its feed is missing.
        build = 4 * 3 * 2
        qa = 7 * 2 * 3 * 2
        release = 7 * 4 * 2
        both = 7 * 2 * 2
        self.assertEqual(data["cases"]["pairs"], build + qa + release + both)
        blocked = 4 * build + 2 * qa + 2 * release + 3 * both
        self.assertEqual(data["outcomes"]["blocked"], blocked)
        self.assertEqual(data["outcomes"]["changed"], 252)
        self.assertEqual(data["outcomes"]["renew"], 56)

    def test_strong_baseline_and_three_other_review_strategies(self):
        for name, reviews, excess in (("available", 612, 96), ("outages", 768, 64)):
            row = self.results[name]
            expected = dict(reviews=reviews, missed_stale=0, missed_blocked=0, excess=0)
            self.assertEqual(row["active_ids"], expected)
            self.assertEqual(row["premisewire"], expected)
            self.assertEqual(row["any_event"]["excess"], excess)
            self.assertEqual(row["any_event"]["reviews"], reviews + excess)
            self.assertEqual(row["review_all"]["excess"], row["outcomes"]["current"])
            self.assertEqual(row["verdict_only"]["missed_stale"], row["outcomes"]["renew"])
            self.assertEqual(row["verdict_only"]["missed_blocked"], 0)

    def test_shared_withdrawal_preserves_independent_qa_support(self):
        old, _ = next(_cases(()))
        old = old | {"qa": ("tested",)}
        new = old | {"build": old["build"] + _BUILD["withdrawn"]}
        self.assertEqual(
            _replay(new)[1],
            {
                "build": "unknown",
                "qa": "supported",
                "release": "unknown",
                "coord": "unknown",
                "docs": "supported",
            },
        )
        row = _measure(old, new, ())
        self.assertEqual(row["outcomes"], dict(current=1, renew=1, changed=3, blocked=0))
        self.assertEqual(row["verdict_only"]["missed_stale"], 1)

    def test_quiet_control_and_reissued_evidence(self):
        old, _ = next(_cases(()))
        for scenario in ("replay", "note", "resolved", "reissued"):
            new = old | {"build": old["build"] + _BUILD[scenario]}
            row = _measure(old, new, ())
            self.assertEqual(row["outcomes"]["renew"], 4 if scenario == "reissued" else 0)
            self.assertEqual(row["any_event"]["reviews"], 0 if scenario == "replay" else 4)
            self.assertEqual(row["verdict_only"]["reviews"], 0)

    def test_scoring_rejects_double_counted_origin_at_the_join(self):
        old, _ = next(_cases(()))
        new = old | {"build": old["build"] + _BUILD["failure"]}
        wrong = trace_network(_render(old), _render(new))
        wrong["nodes"]["coord"]["origins"] = ["build", "build"]
        with patch("experiments.network.trace_network", return_value=wrong):
            with self.assertRaisesRegex(RuntimeError, "unexpected trace at coord"):
                _measure(old, new, ())
