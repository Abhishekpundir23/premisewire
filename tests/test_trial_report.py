"""The paired review page preserves scoped evidence, missing answers and timing limits."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

from premisewire import WireError, canonical
from premisewire.pilot import freeze_pilot, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan
from premisewire.trial import design_trial, response_template, trial_report, trial_task
from premisewire.trial_report import render_report


def embedded(page: str) -> dict:
    raw = page.split('<script id="trial-data" type="application/json">', 1)[1]
    return json.loads(raw.split("</script>", 1)[0])


def example(*, observed=False, balanced=False):
    """One conflict, one incomplete reference and one missing answer."""
    plan = demo_plan()
    plan["cases"] = plan["cases"][:4:2] if balanced else plan["cases"][:3]
    frozen = freeze_pilot(plan)
    design = design_trial(frozen, expected=frozen["digest"], reviewers=["one", "two"])
    options = dict(expected=design["digest"])
    reference = review_template(pilot_sheet(frozen, expected=frozen["digest"]))
    for label in reference["reviews"]:
        label.update(status="unknown", receipt_current=False)
    forms = []
    for alias in design["reviewers"]:
        task = trial_task(frozen, design, reviewer=alias, **options)
        form = response_template(task)
        for i, (case, row) in enumerate(zip(task["cases"], form["responses"], strict=True)):
            manual = case["method"] == "manual"
            if i == 1:
                next(r for r in reference["reviews"] if r["id"] == case["id"])["status"] = None
            if i == 2 and manual:
                row["history"].append(dict(status=None, receipt_current=None, elapsed_ms=10))
                continue
            row["history"].append(
                dict(
                    status="supported" if manual else "unknown",
                    receipt_current=manual,
                    elapsed_ms=901 if manual else 911,
                )
            )
        forms.append(form)
    return trial_report(
        frozen, design, responses=forms, reference=reference, observed=observed, **options
    )


class TrialReportTest(unittest.TestCase):
    def test_same_pairs_and_method_specific_scores_remain_distinct(self):
        report = example()
        page = render_report(report)
        self.assertEqual(page, render_report(report))
        self.assertIn(canonical(report).replace("<", "\\u003c"), page)
        data = embedded(page)
        self.assertEqual(data, report)
        summary = data["summary"]
        self.assertEqual(summary["scored_pairs"], 1)
        self.assertEqual(summary["paired_errors"], {"manual": 1, "assisted": 0})
        self.assertEqual(summary["methods"]["assisted"]["scored"], 2)
        self.assertEqual(summary["methods"]["manual"]["skipped"], 1)
        self.assertTrue(data["rows"][1]["conflict"])
        self.assertEqual(data["rows"][1]["manual"]["differences"], [])
        self.assertIs(data["rows"][1]["reference"]["receipt_current"], False)

    def test_timing_eligibility_is_separate_from_attestation(self):
        for observed in (False, True):
            with self.subTest(observed=observed):
                data = embedded(render_report(example(observed=observed)))
                self.assertIs(data["observed"], observed)
                summary = data["summary"]
                self.assertEqual(summary["timing_pairs"], 2)
                self.assertEqual(summary["manual_median_us"], 901000 if observed else None)
                self.assertEqual(summary["assisted_median_us"], 911000 if observed else None)
                # Same reviewer on both timed manual cases. No percentage is justified.
                self.assertIsNone(summary["reduction_bps"])

    def test_balanced_timing_can_preserve_a_negative_reduction(self):
        page = render_report(example(observed=True, balanced=True))
        summary = embedded(page)["summary"]
        self.assertEqual(summary["timing_runs"], 2)
        self.assertLess(summary["reduction_bps"], 0)

    def test_omitted_responses_and_selected_runs_only(self):
        for n in (1, 20):
            with self.subTest(cases=n):
                plan = demo_plan()
                plan["cases"] = plan["cases"][:n]
                frozen = freeze_pilot(plan)
                design = design_trial(
                    frozen, expected=frozen["digest"], reviewers=["one", "two"], scope="holdout"
                )
                report = trial_report(frozen, design, expected=design["digest"])
                page = render_report(report)
                self.assertEqual(embedded(page), report)
                self.assertEqual(report["response_digests"], {})
                self.assertEqual(report["summary"]["answer_pairs"], 0)
                self.assertEqual(bool(report["rows"]), n > 1)
                for key, item in frozen["assignments"].items():
                    if item["split"] != "holdout":
                        self.assertNotIn(key, page)

    def test_job_names_are_inert_and_preserved_verbatim(self):
        report = example()
        name = '</ScRiPt><img src=x> & "日本語" __TRIAL_DATA__ __SCRIPT_HASH__ __STYLE_HASH__'
        report["required"].append(name)
        original = deepcopy(report)
        page = render_report(report)
        self.assertEqual(report, original)
        self.assertEqual(embedded(page), original)
        self.assertEqual(page.lower().count("</script>"), 2)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)

    def test_printable_report_only_authorizes_static_inline_blocks(self):
        page = render_report(example())
        policy = page.split('http-equiv="Content-Security-Policy" content="')[1].split('"')[0]
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            expected = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{expected}'", policy)
        for directive in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(directive, policy)
        for token in ("unsafe-inline", "src=", "fetch(", "localStorage", "sessionStorage"):
            self.assertNotIn(token, page)
        self.assertIn("@media print", page)
        self.assertIn("premisewire pilot replay frozen.json", page)

    def test_other_documents_cannot_be_rendered_as_review_results(self):
        with self.assertRaises(WireError):
            render_report(freeze_pilot(demo_plan()))
