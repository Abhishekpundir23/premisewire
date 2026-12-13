"""Check the release-desk replay independently of the browser presentation."""

import json
import unittest
from unittest.mock import patch

from examples import brief_demo


class BriefDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = brief_demo.records()

    def test_checked_answers_follow_the_publication_and_the_target(self):
        scenarios = ("review", "passed", "missing", "restored", "offline")
        expected = {
            "qa": ("rely", "refresh", "wait", "refresh", "wait"),
            "release": ("reject", "refresh", "wait", "refresh", "wait"),
            "support": ("rely", "rely", "rely", "rely", "wait"),
        }
        self.assertEqual(self.data.keys(), expected.keys())
        for node, cases in self.data.items():
            self.assertEqual(set(cases), set(scenarios))
            for index, view in enumerate(scenarios):
                with self.subTest(node=node, view=view):
                    brief = cases[view]["brief"]
                    claim = brief["claim"]
                    history, now = (brief["assessment"][key] for key in ("at_acceptance", "now"))
                    self.assertEqual(history["decision"], expected[node][0])
                    self.assertEqual(now["decision"], expected[node][index])
                    self.assertEqual(claim["revision"], (2, 3, 4, 5, None)[index])
                    self.assertEqual(claim["revision"], now["revision"])
                    self.assertEqual(claim["decision"], now["decision"])
                    self.assertEqual((claim["node"], claim["time"]), (node, "now"))
                    self.assertTrue(brief["explanation"])
                    self.assertEqual(len(claim["citation"]), 64)
            self.assertEqual(
                cases["offline"]["brief"]["assessment"]["now"]["availability"],
                "authority_unreachable",
            )
            self.assertEqual(
                cases["missing"]["brief"]["assessment"]["now"]["missing"],
                [] if node == "support" else ["build"],
            )

    def test_the_same_snapshot_at_a_later_revision_changes_the_citation(self):
        for cases in self.data.values():
            prior = cases["passed"]["brief"]
            restored = cases["restored"]["brief"]
            self.assertEqual(
                prior["assessment"]["now"]["snapshot"], restored["assessment"]["now"]["snapshot"]
            )
            self.assertNotEqual(prior["claim"]["citation"], restored["claim"]["citation"])
            repeated = cases["restored"]["comparisons"]["reuse"]
            self.assertEqual(repeated["proposal"], prior["claim"])
            self.assertEqual(repeated["comparison"]["differences"], ["citation", "revision"])

    def test_all_simulated_inputs_are_separate_from_the_checked_claim(self):
        outcomes = {
            "absent": "absent",
            "copy": "matched",
            "citation": "invalid",
            "time": "mismatch",
            "decision": "mismatch",
            "revision": "mismatch",
            "request": "mismatch",
            "abstain": "mismatch",
        }
        for node, cases in self.data.items():
            for view, data in cases.items():
                claim = data["brief"]["claim"]
                modes = outcomes | {"reuse": "matched" if view == "review" else "mismatch"}
                self.assertEqual(data["comparisons"].keys(), modes.keys())
                for name, entry in data["comparisons"].items():
                    with self.subTest(node=node, view=view, proposal=name):
                        compared = entry["comparison"]
                        self.assertEqual(compared["outcome"], modes[name])
                        proposal = entry["proposal"]
                        if name == "citation":
                            self.assertNotIn("citation", proposal)
                        if name == "absent":
                            self.assertIsNone(proposal)
                        fields = []
                        if compared["outcome"] == "mismatch":
                            fields = sorted(k for k in claim if claim[k] != proposal[k])
                            self.assertTrue(fields)
                        self.assertEqual(compared["differences"], fields)

    def test_embedded_records_are_escaped_and_self_contained(self):
        page = brief_demo.render()
        raw = page.split('<script id="records" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(raw), self.data)
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__BRIEFS__", "Lab approved the device", ".sqlite"):
            self.assertNotIn(value, page)
        with patch.object(brief_demo, "records", return_value=["</script><b>example</b>"]):
            self.assertEqual(brief_demo.render().count("</script>"), 2)
