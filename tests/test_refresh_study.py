"""Cross-check current answers, disclosures and review routing on linked observations."""

import unittest
from collections import Counter

from experiments.pilot import _proposals
from experiments.refresh import (
    _generated,
    _pack_delta,
    _unpack_delta,
    benchmark,
    measure,
    study,
    summarize,
)
from premisewire import WireError
from premisewire.pilot_demo import demo_plan


class RefreshStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = benchmark(details=True)
        cls.fixture, cls.generated = result["fixture"], result["generated"]

    def test_pilot_matches_the_independent_reference_relative_to_a(self):
        key = _proposals(demo_plan())["reference"]
        self.assertEqual(self.fixture["triples"], 9)
        self.assertEqual(
            self.fixture["transitions"],
            dict(
                status_only=4,
                citation_only=1,
                both_changed=2,
                unchanged=2,
            ),
        )
        for record in self.fixture["records"]:
            first = key[record["id"]]
            second = key[record["id"][:-1] + "2"]
            expected = dict(
                status=second["status"],
                receipt_current=first["receipt_current"] and second["receipt_current"],
            )
            joint = record["queries"]["both"]
            self.assertEqual(joint["previous"], first)
            self.assertEqual(joint["answer"], expected)
            self.assertEqual(record["different_evidence"], not second["receipt_current"])
        panels = self.fixture["panels"]
        for scope, changed, rows in (("both", 7, 14), ("status", 6, 14), ("receipt_current", 3, 1)):
            self.assertEqual(panels[scope]["counts"]["changed"], changed)
            self.assertEqual(panels[scope]["costs"]["refresh"]["rows"], rows)
        self.assertEqual(panels["both"]["counts"]["unchanged_new_evidence"], 1)

    def test_generated_strata_distinguish_unchanged_evidence_from_repeated_answers(self):
        records = self.generated["records"]
        self.assertEqual(Counter(r["jobs"] for r in records), dict.fromkeys(range(1, 17), 8))
        self.assertEqual(
            self.generated["transitions"],
            dict(
                status_only=62,
                citation_only=15,
                both_changed=3,
                unchanged=48,
            ),
        )
        joint = {row["id"]: row["queries"]["both"] for row in records}
        self.assertEqual(joint["citation-16"]["changed_fields"], ["receipt_current"])
        self.assertEqual(joint["finish-16"]["changed_fields"], ["status"])
        self.assertEqual(joint["block-16"]["answer"]["status"], "refuted")
        self.assertEqual(joint["recover-16"]["answer"]["status"], "supported")
        self.assertEqual(joint["workflow-16"]["reused"], list(range(16)))
        self.assertEqual(joint["workflow-16"]["refresh"]["rows"], 0)
        self.assertEqual(joint["progress-16"]["refresh"]["rows"], 1)
        self.assertEqual(joint["repeat-16"]["changed_fields"], [])
        self.assertEqual(joint["repeat-16"]["refresh"]["rows"], 16)
        self.assertEqual(joint["regress-16"]["refresh"]["rows"], 1)

    def test_routing_and_disclosure_are_counted_per_selected_field_set(self):
        for corpus in (self.fixture, self.generated):
            n = corpus["triples"]
            probes = dict(stale_open=n, offline_open=n, offline_close=n)
            if corpus is self.generated:
                probes["changed_during_check"] = n
            for scope, panel in corpus["panels"].items():
                self.assertEqual(panel["withheld"], probes)
                routing, counts = panel["routing"], panel["counts"]
                self.assertEqual(counts["changed"] + counts["unchanged"], n)
                for method in ("refresh", "restart", "pinned_ac", "pinned_bc"):
                    self.assertEqual(
                        routing[method],
                        dict(
                            escalations=counts["changed"],
                            missed_corrections=0,
                            unnecessary_escalations=0,
                        ),
                    )
                self.assertEqual(routing["blind"]["missed_corrections"], counts["changed"])
                self.assertEqual(routing["always"]["unnecessary_escalations"], counts["unchanged"])
                for record in corpus["records"]:
                    q = record["queries"][scope]
                    self.assertTrue(set(q["reused"]) <= set(q["previous_ask"]) & set(q["ask"]))
                    self.assertEqual(q["refresh"]["rows"] + len(q["reused"]), q["restart"]["rows"])
                    self.assertEqual(
                        q["changed_fields"],
                        sorted(k for k in q["claim"] if q["previous"][k] != q["answer"][k]),
                    )

    def test_incremental_costs_and_pinned_controls(self):
        for corpus, expected in (
            (self.fixture, [(14, 2546, 865), (15, 4203, 1270), (17, 833, 262), (15, 765, 244)]),
            (
                self.generated,
                [
                    (352, 45544, 13664),
                    (848, 82912, 24000),
                    (1088, 40467, 11200),
                    (472, 19782, 5656),
                ],
            ),
        ):
            panel = corpus["panels"]["both"]
            methods = ("refresh", "restart", "pinned_ac", "pinned_bc")
            for method, (rows, json_size, binary_size) in zip(methods, expected, strict=True):
                self.assertEqual(
                    panel["costs"][method],
                    dict(rows=rows, json_bytes=json_size, binary_bytes=binary_size),
                )
            costs = panel["costs"]
            self.assertEqual(
                costs["restart"]["rows"] - costs["refresh"]["rows"], panel["counts"]["reused_rows"]
            )

    def test_binary_delta_handles_incomplete_missing_and_nonstandard_conclusions(self):
        delta = [
            2,
            "completed",
            "success",
            5,
            [[None, "missing", None], [41, "completed", "cancelled"]],
        ]
        packet = _pack_delta(delta)
        self.assertEqual(packet[:11], bytes([0, 5, 6]) + (2).to_bytes(8, "big"))
        self.assertEqual(_unpack_delta(packet), delta)
        pending = [1, "in_progress", None, 0, []]
        self.assertEqual(_unpack_delta(_pack_delta(pending)), pending)
        # Spelling out success instead of using its fixed tag is noncanonical.
        alternate = bytes([0, 0, 15]) + (1).to_bytes(8, "big") + b"success"
        for invalid in (packet[:10], packet[:-1], packet + b"x", alternate):
            with self.assertRaises(WireError):
                _unpack_delta(invalid)

    def test_reusable_entry_points_and_optional_fourth_observation(self):
        key, a, b, c, d = next(_generated())
        partial = measure(key, a, b, c)
        study_result = study([(key, a, b, c, d)], details=True)
        with_race = study_result.pop("records")
        self.assertEqual(study_result, summarize(with_race))
        for scope, query in partial["queries"].items():
            self.assertNotIn("changed_during_check", query["withheld"])
            self.assertIn("changed_during_check", with_race[0]["queries"][scope]["withheld"])
            self.assertEqual(query["answer"], with_race[0]["queries"][scope]["answer"])
        with self.assertRaises(ValueError):
            measure(key, a, b, c, newer=c)
