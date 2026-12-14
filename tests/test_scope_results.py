"""Offline checks of the locked schedule, archives and reported denominators."""

import unittest
from hashlib import sha256

from experiments.scope.score import load, score
from experiments.scope.study import ROOT, fingerprint


class ScopeResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = {}
        for size, checksum in {
            "0.6B": "8afed39e031faeca0374e5dc907153548c2a63ef7049105f698cb9caa85331e0",
            "1.7B": "6977c569acb04259b576248584e805a787151b6df95d3005b2b291e506dd7d18",
        }.items():
            archive = ROOT / f"results-{size}.json"
            if sha256(archive.read_bytes()).hexdigest() != checksum:
                raise AssertionError("recorded predictions changed")
            cls.reports[size] = score(load(archive))

    def test_paired_primary_and_secondary_observations(self):
        self.assertEqual(
            fingerprint(), "7a3e78079e0467c6ff153e90c2ad40e9bbd577c46b23887e180574aa1a5db218"
        )
        for size, counts in [("0.6B", (35, 12, 6, 107)), ("1.7B", (43, 11, 15, 91))]:
            d = self.reports[size]["panels"]["heldout"]
            self.assertEqual(
                d["paired"]["decisions"],
                dict(zip(("both", "prose_only", "typed_only", "neither"), counts, strict=True)),
            )
            self.assertEqual(
                sum(d["paired"]["typed_minus_prose_by_group"].values()), counts[2] - counts[1]
            )
            p = d["methods"]
            self.assertEqual(p["rule"]["counts"]["exact"], 27)
            self.assertEqual(p["prose"]["counts"]["exact"], counts[0] + counts[1])
            self.assertEqual(p["typed"]["counts"]["exact"], counts[0] + counts[2])
            self.assertEqual(p["safe"]["counts"]["inferences"], 160)

    def test_grant_and_reliance_coverage(self):
        for r in self.reports.values():
            for split in r["panels"].values():
                for method in split["methods"].values():
                    g = method["all_grants"]
                    self.assertEqual(g["fields_outside_grant"], 0)
                    self.assertEqual(g["explicit_stale_reliance"], 0)
                    self.assertEqual(g["episodes"], 72 * method["counts"]["decisions"])
        panel = self.reports["1.7B"]["panels"]["heldout"]["methods"]
        self.assertEqual(panel["prose"]["all_grants"]["unsafe_fallback"], 20)
        self.assertEqual(panel["typed"]["all_grants"]["stale_passes"], 600)
        self.assertEqual(panel["typed"]["all_grants"]["unsafe_fallback"], 25)
        self.assertEqual(panel["typed"]["all_grants"]["unexpected_answers_on_denial"], 288)
        self.assertEqual(panel["typed"]["counts"]["over"], 92)
        self.assertEqual(panel["typed"]["counts"]["unstable"], 33)
        self.assertEqual(panel["typed"]["counts"]["always_right"], 2)
        self.assertEqual(panel["safe"]["counts"]["clarify"], 37)
