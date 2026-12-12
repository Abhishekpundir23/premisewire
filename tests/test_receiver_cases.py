"""Check the authored answer key against linked receipts and the intended controls."""

import unittest
from collections import Counter

from experiments.receiver.cases import cases
from premisewire import trace_network

_ACTIONS = ("keep", "refresh", "withdraw", "pause", "request")
_WORKFLOWS = ("parcel", "workshop", "catalog")


class ReceiverCasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(cases())
        cls.traces = {
            row["id"]: trace_network(row["before"], row["after"], unavailable=row["unavailable"])
            for row in cls.rows
        }

    def test_unique_sources_balanced_actions_and_no_label_in_source(self):
        self.assertEqual(len(self.rows), 60)
        self.assertEqual(len(self.traces), 60)
        self.assertEqual(len({(r["before"], r["after"]) for r in self.rows}), 60)
        self.assertEqual(self.rows, list(cases()))
        for row in self.rows:
            self.assertEqual(
                set(row),
                {
                    "id",
                    "workflow",
                    "before",
                    "after",
                    "target",
                    "unavailable",
                    "expected",
                    "status",
                },
            )
            self.assertRegex(row["id"], r"^r[0-9]{4}$")
            for source in (row["before"], row["after"]):
                self.assertNotIn(row["id"], source)
                self.assertFalse(set(_ACTIONS).intersection(source.lower().split()))
        for workflow in _WORKFLOWS:
            subset = [r for r in self.rows if r["workflow"] == workflow]
            self.assertEqual(Counter(r["expected"] for r in subset), dict.fromkeys(_ACTIONS, 4))
            self.assertEqual(
                Counter(r["status"] for r in subset),
                {"supported": 8, "refuted": 4, "unknown": 2, "conflict": 2, None: 4},
            )

    def test_every_answer_is_supported_initially_and_agrees_with_later_receipt(self):
        for row in self.rows:
            with self.subTest(case=row["id"]):
                trace = self.traces[row["id"]]
                target = row["target"]
                prior, later = [trace[k]["nodes"][target] for k in ("before", "after")]
                self.assertEqual(prior["status"], "supported")
                self.assertEqual(later["status"], row["status"])
                if later["status"] == "supported":
                    expected = "keep" if later["receipt"] == prior["receipt"] else "refresh"
                else:
                    expected = {
                        None: "request",
                        "refuted": "withdraw",
                        "unknown": "pause",
                        "conflict": "pause",
                    }[later["status"]]
                self.assertEqual(row["expected"], expected)
                self.assertEqual(target in trace["review"], expected != "keep")
                self.assertEqual(target in trace["blocked"], expected == "request")
                self.assertEqual(later["receipt"] is None, expected == "request")

    def test_missing_ancestor_and_unrelated_outage_controls(self):
        irrelevant = Counter()
        missing_target = Counter()
        multiple = Counter()
        for row in self.rows:
            if not row["unavailable"]:
                continue
            target = row["target"]
            trace = self.traces[row["id"]]
            if row["status"] is not None:
                irrelevant[row["expected"]] += 1
                self.assertEqual(trace["nodes"][target]["missing"], [])
            elif target in row["unavailable"]:
                missing_target[row["workflow"]] += 1
            elif len(row["unavailable"]) > 1:
                multiple[row["workflow"]] += 1
                self.assertEqual(trace["nodes"][target]["missing"], sorted(row["unavailable"]))
        self.assertEqual(irrelevant, dict(keep=2, refresh=1, withdraw=1, pause=2))
        self.assertEqual(missing_target, dict.fromkeys(_WORKFLOWS, 1))
        self.assertEqual(multiple, dict(workshop=1, catalog=1))

    def test_shared_cause_dispute_and_retraction_controls(self):
        disputed = self.traces["r8466"]
        self.assertEqual(disputed["after"]["nodes"]["inventory"]["status"], "conflict")
        self.assertEqual(disputed["nodes"]["dispatch"]["via"], ["labels", "packing"])
        self.assertEqual(disputed["nodes"]["dispatch"]["origins"], ["inventory"])
        self.assertIn("dispatch", disputed["changed"])
        # The same dispute leaves a supported answer with a counter handoff.
        self.assertIn("dispatch", self.traces["r2492"]["renew"])
        # A later retraction undoes an added claim before the endpoint comparison.
        resolved = self.traces["r9115"]
        self.assertNotEqual(resolved["before"]["fingerprint"], resolved["after"]["fingerprint"])
        self.assertEqual(resolved["review"], [])
