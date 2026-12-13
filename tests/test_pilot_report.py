"""The release pilot report travels as one deterministic, inert HTML document."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

from premisewire import WireError
from premisewire.pilot import freeze_pilot, pilot_report, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan
from premisewire.pilot_report import render_report
from premisewire.protocol import canonical


def embedded(page: str) -> dict:
    data = page.split('<script id="pilot-data" type="application/json">', 1)[1]
    return json.loads(data.split("</script>", 1)[0])


class PilotReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = freeze_pilot(demo_plan())
        cls.expected = cls.frozen["digest"]

    def test_only_selected_rows_and_exclusions_are_embedded(self):
        for scope in ("all", "development", "holdout"):
            with self.subTest(scope=scope):
                report = pilot_report(self.frozen, expected=self.expected, scope=scope)
                page = render_report(report)
                self.assertEqual(page, render_report(report))
                self.assertEqual(embedded(page), report)
                self.assertIn(canonical(report).replace("<", "\\u003c"), page)
                visible = {item["id"] for item in report["rows"] + report["exclusions"]}
                for key in self.frozen["assignments"].keys() - visible:
                    self.assertNotIn(key, page)
                self.assertIn("premisewire pilot replay frozen.json", page)
                self.assertIn("--format html > case.html", page)
                self.assertIn("@media print", page)

    def test_rejects_an_entire_frozen_input_in_place_of_a_scoped_report(self):
        with self.assertRaises(WireError):
            render_report(self.frozen)

    def test_empty_split_does_not_gain_labels_or_durations(self):
        plan = demo_plan()
        plan["cases"] = plan["cases"][:1]
        tiny = freeze_pilot(plan)
        report = pilot_report(tiny, expected=tiny["digest"], scope="holdout")
        page = render_report(report)
        self.assertEqual(embedded(page), report)
        self.assertEqual(embedded(page)["rows"], [])
        self.assertIsNone(embedded(page)["summary"]["reduction_bps"])
        self.assertIn("No labels", page)
        self.assertIn("No paired durations", page)

    def test_partial_labels_and_times_preserve_false_and_null(self):
        sheet = pilot_sheet(self.frozen, expected=self.expected, scope="all")
        answers = review_template(sheet)
        first, second = answers["reviews"][:2]
        first.update(receipt_current=False, baseline_ms=499, premisewire_ms=521)
        second.update(status="supported", baseline_ms=301)
        report = pilot_report(self.frozen, expected=self.expected, scope="all", reviews=answers)
        saved = embedded(render_report(report))
        self.assertEqual(saved, report)
        self.assertIs(saved["rows"][0]["review"]["receipt_current"], False)
        self.assertIsNone(saved["rows"][1]["review"]["receipt_current"])
        self.assertEqual(saved["summary"]["timing_pairs"], 1)
        self.assertEqual(saved["summary"]["baseline_median_us"], 499000)
        self.assertLess(saved["summary"]["reduction_bps"], 0)

    def test_names_and_template_markers_stay_inert(self):
        report = pilot_report(self.frozen, expected=self.expected, scope="all")
        name = '</ScRiPt><img src=x> "測試" & __PILOT_DATA__ __STYLE_HASH__ __SCRIPT_HASH__'
        report["required"].append(name)
        report["rows"][0]["revisit"].append(name)
        report["exclusions"][0]["reason"] = "Missing job " + name
        snapshot = deepcopy(report)
        page = render_report(report)
        self.assertEqual(snapshot, report)
        self.assertEqual(embedded(page), snapshot)
        self.assertEqual(page.lower().count("</script>"), 2)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("insertAdjacentHTML", page)

    def test_offline_policy_pins_only_the_static_script_and_style(self):
        report = pilot_report(self.frozen, expected=self.expected)
        page = render_report(report)
        policy = page.split('http-equiv="Content-Security-Policy" content="')[1].split('"')[0]
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", policy)
        for rule in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(rule, policy)
        for forbidden in ("unsafe-inline", "localStorage", "sessionStorage", "fetch(", "src="):
            self.assertNotIn(forbidden, page)
