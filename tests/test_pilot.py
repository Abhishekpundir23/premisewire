"""The plan, raw worksheet, independent reviews and computed report have separate roles."""

import unittest
from copy import deepcopy

from premisewire import WireError, canonical
from premisewire.github import capture_run, verify_change
from premisewire.pilot import (
    freeze_pilot,
    pilot_report,
    pilot_sheet,
    replay_pilot_case,
    review_template,
    verify_pilot_report,
)
from premisewire.pilot_demo import demo_plan


def _capture(run, job, phase):
    sha = f"{run:040x}"
    source = dict(
        databaseId=run,
        headSha=sha,
        attempt=1,
        workflowDatabaseId=42,
        status="in_progress",
        conclusion="",
        url=f"https://github.com/demo/review/actions/runs/{run}/attempts/1",
        jobs=[dict(databaseId=job, name="Build", status=phase, conclusion="")],
    )
    return capture_run(source, sha, ["Build"])


def _case(run, job=None):
    job = job or run + 1000
    return dict(
        id=f"case-{run}",
        run_id=run,
        sha=f"{run:040x}",
        before=_capture(run, job, "queued"),
        after=_capture(run, job, "waiting"),
    )


def _freeze(*cases):
    return freeze_pilot(
        dict(
            format="premisewire/pilot-plan/1",
            repository="demo/review",
            workflow_id=42,
            required=["Build"],
            cases=list(cases),
        )
    )


class FreezeTest(unittest.TestCase):
    def test_order_independent_case_groups_cannot_leak_between_splits(self):
        plan = demo_plan()
        frozen = freeze_pilot(plan)
        plan["cases"].reverse()
        plan["required"].reverse()
        self.assertEqual(freeze_pilot(plan), frozen)
        self.assertNotEqual(frozen["plan"], plan)
        splits = {}
        for case in plan["cases"]:
            row = frozen["assignments"][case["id"]]
            if row["reason"] is None:
                splits.setdefault(case["run_id"], set()).add(row["split"])
        self.assertEqual(len(splits), 9)
        self.assertTrue(all(len(values) == 1 for values in splits.values()))
        self.assertEqual(sum("holdout" in values for values in splits.values()), 3)
        # Changing an ID alone cannot move a run but requires a new pin.
        original = plan["cases"][-1]
        old = original["id"]
        original["id"] = "renamed"
        new = freeze_pilot(plan)
        self.assertNotEqual(new["digest"], frozen["digest"])
        self.assertEqual(new["assignments"]["renamed"], frozen["assignments"][old])

    def test_small_or_empty_selections_are_reported(self):
        for n in (1, 2, 3, 4, 8, 30):
            f = _freeze(*(_case(run + 1) for run in range(n)))
            report = pilot_report(f, expected=f["digest"], scope="holdout")
            s = report["summary"]
            self.assertEqual(s["runs"], (n + 2) // 3 if n >= 3 else 0)
            if n < 3:
                self.assertEqual(report["rows"], [])
                self.assertIn("No holdout", " ".join(s["warnings"]))
            self.assertIsNone(s["reduction_bps"])
            self.assertEqual(s["status_labels"], 0)
        invalid = _case(3)
        invalid["after"] = None
        f = _freeze(invalid)
        self.assertEqual(pilot_report(f, expected=f["digest"])["summary"]["eligible"], 0)

    def test_malformed_plans_have_no_usable_assignment(self):
        plan = demo_plan()
        single = plan["cases"][0]
        for changes in (
            dict(cases=[]),
            dict(cases=[single] * 31),
            dict(cases=[single] * 2),
            dict(required=[]),
            dict(required=["Build"] * 2),
            dict(required=[None]),
            dict(repository="unbound"),
            dict(workflow_id=True),
            dict(format="wrong"),
            dict(review="leaked"),
            dict(cases=[single | dict(id="INVALID")]),
            dict(cases=[single | dict(run_id=2**53)]),
            dict(cases=[single | dict(sha="a")]),
            dict(cases=[single | dict(status="supported")]),
        ):
            with self.assertRaises(WireError):
                freeze_pilot(plan | changes)

    def test_pin_and_evidence_errors_are_visible_exclusions(self):
        for field, value in (
            ("repository", "demo/other"),
            ("workflow_id", 8),
            ("required", ["Other"]),
        ):
            plan = _freeze(_case(1))["plan"] | {field: value}
            f = freeze_pilot(plan)
            self.assertIsNotNone(f["assignments"]["case-1"]["reason"])
        for changes in (
            dict(sha="b" * 40),
            dict(run_id=3),
            dict(after={}),
            dict(after=_case(1)["before"]),
        ):
            f = _freeze(_case(1) | changes)
            self.assertIsNotNone(f["assignments"]["case-1"]["reason"])
            with self.assertRaisesRegex(WireError, "excluded"):
                replay_pilot_case(f, "case-1", expected=f["digest"])
        bad = _case(1)
        bad["after"]["jobs"]["Build"]["status"] = "completed"
        f = _freeze(bad)
        self.assertIn("fingerprint", f["assignments"]["case-1"]["reason"])

    def test_duplicate_reversed_phase_tie_and_conflicts_are_not_extra_cases(self):
        a = _case(1)
        b = a | dict(id="later", before=a["after"], after=a["before"])
        f = _freeze(a, b, a | dict(id="repeat"))
        report = pilot_report(f, expected=f["digest"])
        self.assertEqual(len(report["rows"]), 1)
        self.assertEqual(len(report["exclusions"]), 2)
        f = _freeze(a, _case(1, 1234) | dict(id="fork"))
        self.assertTrue(all("Conflicting" in info["reason"] for info in f["assignments"].values()))

    def test_one_job_cannot_belong_to_two_workflow_runs(self):
        f = _freeze(_case(1, 300), _case(2, 300), _case(3, 301))
        result = pilot_report(f, expected=f["digest"], scope="all")
        self.assertEqual([r["id"] for r in result["rows"]], ["case-3"])
        self.assertEqual(len(result["exclusions"]), 2)
        self.assertTrue(all("job ID" in row["reason"] for row in result["exclusions"]))

    def test_frozen_pin_is_external_and_assignments_are_recomputed(self):
        f = _freeze(_case(1))
        for kind in ("digest", "plan", "assignment", "extra"):
            m = deepcopy(f)
            if kind == "digest":
                m["digest"] = "0" * 64
            elif kind == "plan":
                m["plan"]["cases"][0]["id"] = "another"
            elif kind == "assignment":
                m["assignments"]["case-1"]["split"] = "holdout"
            else:
                m["extra"] = None
            with self.assertRaises(WireError):
                pilot_sheet(m, expected=m["digest"])
        with self.assertRaises(WireError):
            pilot_report(f, expected="0" * 64)
        with self.assertRaises(WireError):
            pilot_report(f, expected=f["digest"], scope="hidden")
        with self.assertRaises(WireError):
            replay_pilot_case(f, "unknown", expected=f["digest"])


class IndependentReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = freeze_pilot(demo_plan())
        cls.pin = cls.f["digest"]
        cls.dev = pilot_sheet(cls.f, expected=cls.pin)
        cls.hold = pilot_sheet(cls.f, expected=cls.pin, scope="holdout")

    def report(self, reviews=None, scope="development"):
        return pilot_report(self.f, expected=self.pin, scope=scope, reviews=reviews)

    def test_worksheet_projects_only_raw_selected_job_observations(self):
        self.assertEqual(len(self.dev["cases"]), 12)
        self.assertEqual(len(self.hold["cases"]), 6)
        self.assertFalse(
            {c["run_id"] for c in self.dev["cases"]} & {c["run_id"] for c in self.hold["cases"]}
        )
        for sheet in (self.dev, self.hold):
            for key in (
                "receipt_current",
                "run_conclusion",
                "state",
                "fingerprint",
                "supported",
                "refuted",
                "unknown",
                "reason",
            ):
                self.assertNotIn('"' + key + '"', canonical(sheet))
            for c in sheet["cases"]:
                for side in ("before", "after"):
                    self.assertEqual(c[side].keys(), {"attempt", "jobs"})
                    for job in c[side]["jobs"].values():
                        self.assertEqual(job.keys(), {"id", "conclusion", "status"})
        self.assertEqual(self.report(), self.report(review_template(self.dev)))
        self.assertIn("refuted", " ".join(self.report(scope="holdout")["summary"]["warnings"]))

    def test_complete_timing_pairs_only_and_unknown_is_a_real_label(self):
        form = review_template(self.dev)
        a, b, c, d = form["reviews"][:4]
        a.update(status="unknown", receipt_current=False, baseline_ms=3, premisewire_ms=1)
        b.update(baseline_ms=2, premisewire_ms=2)
        c.update(status="unknown", baseline_ms=999)
        d.update(premisewire_ms=999)
        s = self.report(form)["summary"]
        self.assertEqual((s["status_labels"], s["receipt_labels"], s["timing_pairs"]), (2, 1, 2))
        self.assertEqual((s["baseline_median_us"], s["premisewire_median_us"]), (2500, 1500))
        self.assertEqual(s["reduction_bps"], 4000)
        a["premisewire_ms"] = 10
        self.assertEqual(self.report(form)["summary"]["reduction_bps"], -14000)
        b["baseline_ms"] = None
        self.assertEqual(self.report(form)["summary"]["reduction_bps"], -23334)
        a["baseline_ms"] = None
        self.assertIsNone(self.report(form)["summary"]["baseline_median_us"])

    def test_review_errors_have_separate_denominators_and_replay(self):
        form = review_template(self.dev)
        positive = next(r for r in self.report()["rows"] if r["status"] == "supported")
        review = next(v for v in form["reviews"] if v["id"] == positive["id"])
        review.update(status="refuted", receipt_current=not positive["receipt_current"])
        report = self.report(form)
        s = report["summary"]
        self.assertEqual((s["positive_labels"], s["false_positives"]), (1, 1))
        row = next(r for r in report["rows"] if r["id"] == positive["id"])
        self.assertEqual(row["differences"], ["review_status", "review_receipt"])
        change = replay_pilot_case(self.f, row["id"], expected=self.pin)
        self.assertEqual(
            change,
            verify_change(change, before=row["before_fingerprint"], after=row["after_fingerprint"]),
        )
        self.assertEqual(
            report, verify_pilot_report(report, self.f, expected=self.pin, reviews=form)
        )
        with self.assertRaises(WireError):
            verify_pilot_report(report, self.f, expected=self.pin)
        report["summary"]["false_positives"] = True
        with self.assertRaises(WireError):
            verify_pilot_report(report, self.f, expected=self.pin, reviews=form)

    def test_disjoint_forms_can_be_combined_only_in_the_requested_scope(self):
        dev, hold = review_template(self.dev), review_template(self.hold)
        dev["reviews"][0]["status"] = "supported"
        hold["reviews"][0]["status"] = "refuted"
        union = self.report([dev, hold], scope="all")
        self.assertEqual(union, self.report([hold, dev], scope="all"))
        self.assertEqual(union["summary"]["status_labels"], 2)
        for bad in ([dev, dev], hold, [], False, dev | dict(pilot="0" * 64), dev | dict(extra=2)):
            with self.assertRaises(WireError):
                self.report(bad)

    def test_wrong_types_and_excluded_cases_are_never_silently_ignored(self):
        blank = review_template(self.dev)
        row = blank["reviews"][0]
        for changes in (
            dict(baseline_ms=0),
            dict(premisewire_ms=True),
            dict(baseline_ms=86400001),
            dict(status="yes"),
            dict(receipt_current=1),
            dict(status=[]),
            dict(extra=None),
            dict(id="run-10-1"),
            dict(id="missing"),
        ):
            with self.assertRaises(WireError):
                self.report(blank | dict(reviews=[row | changes]))
        self.assertEqual(self.report(blank | dict(reviews=[])), self.report())
