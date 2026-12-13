"""Compare each simulated receipt against explicit desk and authority histories."""

import json
import unittest
from unittest.mock import patch

from examples import checkpoint_demo
from premisewire import canonical


class CheckpointDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = checkpoint_demo.records()
        cls.cases = cls.data["cases"]

    def test_all_desk_outcomes_and_logical_bytes(self):
        scopes = ("local", "snapshot", "network", "dependencies")
        expected = {
            "behind": ("recorded", "held", "held", "held"),
            "caught": ("stale",) * 4,
            "guide": ("recorded", "held", "held", "recorded"),
            "ahead": ("recorded", "held", "recorded", "recorded"),
            "fork": ("recorded", "held", "held", "held"),
            "missing": ("blocked", "held", "held", "held"),
            "late": ("recorded",) * 4,
            "aligned": ("recorded",) * 4,
        }
        self.assertEqual(self.cases.keys(), expected.keys())
        for key, case in self.cases.items():
            self.assertEqual(case["results"].keys(), set(scopes))
            for scope, outcome in zip(scopes, expected[key], strict=True):
                with self.subTest(case=key, scope=scope):
                    row = case["results"][scope]
                    pin, result = row["checkpoint"], row["result"]
                    self.assertEqual(result["outcome"], outcome)
                    self.assertEqual(result["delivery"], self.data["checks"][case["desk"]])
                    self.assertEqual(result["completion"], row["saved"]["completion"])
                    self.assertEqual(result["completion"] is not None, outcome == "recorded")
                    self.assertEqual(result["ack"] is not None, outcome == "recorded")
                    if scope == "local":
                        self.assertIsNone(pin)
                        self.assertEqual(row["bytes"], 0)
                    else:
                        self.assertEqual(pin["scope"], scope)
                        self.assertEqual(row["bytes"], len(canonical(pin).encode()))
                        self.assertEqual(result["gate"]["state"] == "ready", outcome != "held")

    def test_dependency_scope_and_history_disagreements(self):
        def gate(key, scope="dependencies"):
            return self.cases[key]["results"][scope]["result"]["gate"]

        self.assertEqual(gate("behind")["behind"], ["build"])
        self.assertEqual(gate("guide", "network")["behind"], ["docs"])
        self.assertEqual(gate("fork")["fork"], ["build"])
        self.assertEqual(gate("missing")["unavailable"], ["build"])
        self.assertEqual(gate("ahead", "snapshot")["state"], "mismatch")
        guide = self.cases["guide"]["results"]
        self.assertEqual(set(guide["dependencies"]["checkpoint"]["writers"]), {"build", "release"})
        self.assertLess(guide["dependencies"]["bytes"], guide["network"]["bytes"])

    def test_only_the_simulation_sees_the_later_correction(self):
        aligned, late = self.cases["aligned"], self.cases["late"]
        self.assertEqual(aligned["results"], late["results"])
        self.assertEqual(late["authority"], late["desk"])
        self.assertNotEqual(late["authority"], late["latest"])
        checks = self.data["checks"]
        self.assertTrue(checks[late["desk"]]["current"])
        self.assertFalse(checks[late["latest"]]["current"])
        self.assertEqual(checks[late["latest"]]["required_action"], "refresh")
        self.assertEqual(self.data["notice"]["action"], "withdraw")

    def test_page_is_self_contained_and_escapes_records(self):
        page = checkpoint_demo.render()
        payload = page.split('<script type="application/json" id="records">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(payload), self.data)
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__RECORDS__", "Lab approved the device", ".sqlite"):
            self.assertNotIn(value, page)
        with patch.object(checkpoint_demo, "records", return_value=["</script><b>data</b>"]):
            self.assertEqual(checkpoint_demo.render().count("</script>"), 2)
