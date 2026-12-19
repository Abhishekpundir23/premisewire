"""Verify that the offline replay shows the actual run and excludes denied fields."""

import json
import shutil
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch

from examples import policy_demo as demo


def data(page):
    tag = '<script id="study" type="application/json">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


@unittest.skipUnless(shutil.which("node"), "Node.js required for the two-service comparison")
class PolicyDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = demo.study()

    def replay(self, report):
        with patch.object(demo, "study", return_value=report):
            return demo.render()

    def test_all_trials_and_six_cost_rows_reproduce_the_study(self):
        replay = data(self.replay(self.report))
        for key in ("rules", "counts", "cost", "digest_control"):
            self.assertEqual(replay[key], self.report[key])
        self.assertEqual(len(replay["cost"]), 6)
        self.assertEqual(replay["digest_control"]["payload"], replay["cost"]["stamp"]["payload"])
        for shown, actual in zip(replay["rows"], self.report["rows"], strict=True):
            for key in ("key", "scenario", "bytes", "outcome"):
                self.assertEqual(shown[key], actual[key])
            for desk in ("sent", "live"):
                if desk == "live" and shown["outcome"] == "withheld":
                    self.assertEqual(shown[desk], {"status": "skipped"})
                elif actual[desk]["grant"] == "both":
                    for key in ("steps", "status", "version", "truth"):
                        self.assertEqual(shown[desk][key], actual[desk][key])
                else:
                    self.assertEqual(shown[desk], {"status": "denied"})
        changes = [r for r in replay["rows"] if r["scenario"] == "policy"]
        self.assertEqual({r["outcome"] for r in changes}, {"stale"})
        self.assertEqual(
            {r["sent"]["status"] == r["live"]["status"] for r in changes}, {True, False}
        )

    def test_skip_fields_even_if_a_denied_desk_has_records(self):
        report = deepcopy(self.report)
        for row in report["rows"]:
            for desk in ("sent", "live"):
                if row[desk]["grant"] != "both" or (
                    desk == "live" and row["outcome"] == "withheld"
                ):
                    row[desk] = {
                        "grant": "none",
                        "steps": ["hidden-check"],
                        "version": "hidden-code",
                    }
        page = self.replay(report)
        self.assertNotIn("hidden-check", page)
        self.assertNotIn("hidden-code", page)

    def test_cost_and_outcome_mismatch_stop_rendering(self):
        for section, key, field in (
            ("cost", "local", "total"),
            ("cost", "program", "payload"),
            ("rows", 0, "bytes"),
            ("counts", "stale", None),
        ):
            report = deepcopy(self.report)
            if field is None:
                report[section][key] += 1
            elif field == "bytes":
                report[section][key][field]["stamp"] = True
            else:
                report[section][key][field] += 1
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                self.replay(report)

    def test_embedded_rule_text_is_inert(self):
        report = deepcopy(self.report)
        marker = "</script><script>__STYLE_HASH__ __STUDY__</script>"
        report["rules"]["v2"] = marker
        page = self.replay(report)
        self.assertNotIn(marker, page)
        self.assertEqual(data(page)["rules"]["v2"], marker)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            source = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            pin = b64encode(sha256(source.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{pin}'", page)
