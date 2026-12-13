"""Assignment, independent labels, ordered edits and masked timing estimates."""

import unittest
from copy import deepcopy
from itertools import combinations

from experiments.allocation import check
from premisewire import WireError
from premisewire.pilot import freeze_pilot, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan
from premisewire.trial import (
    _order,
    design_trial,
    response_template,
    resume_responses,
    trial_report,
    trial_task,
    verify_trial_report,
)


def _answer(status="supported", current=True, ms=None):
    return dict(status=status, receipt_current=current, elapsed_ms=ms)


class Allocation(unittest.TestCase):
    def setUp(self):
        self.pilot = freeze_pilot(demo_plan())
        self.pin = self.pilot["digest"]

    def design(self, scope="development", names=("a", "b")):
        return design_trial(self.pilot, expected=self.pin, reviewers=names, scope=scope)

    def test_reviewer_order_and_pilot_case_order_do_not_select_an_arm(self):
        expected = self.design("all")
        shuffled = demo_plan()
        shuffled["cases"].reverse()
        self.pilot = freeze_pilot(shuffled)
        self.assertEqual(self.design("all", ["b", "a"]), expected)
        self.assertEqual(
            self.design()["order"] + self.design("holdout")["order"], expected["order"]
        )
        dev = self.design()["order"]
        held = self.design("holdout")["order"]
        self.assertFalse({r["run_id"] for r in dev} & {r["run_id"] for r in held})
        self.assertEqual([g["manual"] for g in dev], ["a", "b"] * 3)
        self.assertEqual([g["manual"] for g in held], ["b", "a", "b"])
        self.assertEqual([r["assisted"] for r in dev], ["b", "a"] * 3)

    def test_uneven_run_sizes_have_minimum_possible_case_gap_at_fixed_run_count(self):
        for sizes in ((1,), (8, 1, 1, 1), (2, 4, 1, 3, 4), (2, 2, 5, 6, 7, 8), (6, 7, 2, 3, 4, 8)):
            groups = {i: range(n) for i, n in enumerate(sizes)}
            for split in ("development", "holdout"):
                order = list(_order(groups, "example/widgets", 42, split))
                self.assertEqual(sorted(i for i, _ in order), list(groups))
                n = sum(k for _, k in order)
                self.assertLessEqual(abs(2 * n - len(groups)), 1)
                chosen = sum(sizes[i] for i, k in order if k)
                self.assertEqual(
                    abs(sum(sizes) - 2 * chosen),
                    min(abs(sum(sizes) - 2 * sum(c)) for c in combinations(sizes, n)),
                )
        self.assertEqual(check(6)["shapes"], 29)

    def test_no_assignment_in_a_missing_holdout(self):
        plan = demo_plan()
        plan["cases"] = plan["cases"][:2]
        frozen = freeze_pilot(plan)
        design = design_trial(
            frozen, reviewers=["a", "b"], scope="holdout", expected=frozen["digest"]
        )
        report = trial_report(frozen, design, expected=design["digest"])
        self.assertEqual(design["order"], [])
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["summary"]["runs"], 0)
        self.assertTrue(report["summary"]["warnings"])

    def test_manual_data_is_an_allowlist_and_each_suggestion_uses_the_same_observations(self):
        d = self.design()
        tasks = [
            trial_task(self.pilot, d, expected=d["digest"], reviewer=a) for a in d["reviewers"]
        ]
        sheet = pilot_sheet(self.pilot, expected=self.pin)
        raw = {c["id"]: c for c in sheet["cases"]}
        for a, b in zip(tasks[0]["cases"], tasks[1]["cases"], strict=True):
            self.assertEqual(a["id"], b["id"])
            by_method = {t["method"]: t for t in (a, b)}
            self.assertEqual(
                by_method["manual"], raw[a["id"]] | dict(method="manual", suggestion=None)
            )
            self.assertEqual(by_method["assisted"]["before"], a["before"])
            self.assertEqual(by_method["assisted"]["after"], a["after"])
            self.assertIsInstance(by_method["assisted"]["suggestion"]["receipt_current"], bool)
        self.assertNotIn("reviewers", tasks[0])
        self.assertNotIn("pilot", tasks[0])

    def test_malformed_and_reassigned_designs_are_rejected(self):
        for aliases in (["a"], ["a", "a"], [None, "b"], ["A", "b"], ["a", "b", "c"], "ab"):
            with self.assertRaises(WireError):
                self.design(names=aliases)
        d = self.design()
        with self.assertRaises(WireError):
            design_trial(self.pilot, expected="0" * 64, reviewers=["a", "b"])
        with self.assertRaises(WireError):
            trial_task(self.pilot, d, expected=d["digest"], reviewer="c")
        with self.assertRaises(WireError):
            trial_task(self.pilot, d, expected=self.pin, reviewer="a")
        t = trial_task(self.pilot, d, expected=d["digest"], reviewer="a")
        t["cases"][0]["method"] = "assisted"
        with self.assertRaises(WireError):
            response_template(t)
        d["order"][0]["manual"] = "b"
        with self.assertRaises(WireError):
            trial_report(self.pilot, d, expected=d["digest"])


class ReviewScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = freeze_pilot(demo_plan())
        pin = cls.frozen["digest"]
        cls.design = design_trial(cls.frozen, expected=pin, reviewers=["a", "b"])
        cls.digest = cls.design["digest"]
        cls.tasks = [
            trial_task(cls.frozen, cls.design, expected=cls.digest, reviewer=r) for r in ("a", "b")
        ]
        cls.blank = review_template(pilot_sheet(cls.frozen, expected=pin))

    def setUp(self):
        self.forms = [response_template(t) for t in self.tasks]
        self.ref = deepcopy(self.blank)
        self.a, self.b = (f["responses"] for f in self.forms)

    def report(self, **options):
        params = dict(expected=self.digest, responses=self.forms, reference=self.ref)
        return trial_report(self.frozen, self.design, **(params | options))

    def verify(self, r, **options):
        params = dict(expected=self.digest, responses=self.forms, reference=self.ref)
        return verify_trial_report(r, self.frozen, self.design, **(params | options))

    def label(self, i, **values):
        row = next(r for r in self.ref["reviews"] if r["id"] == self.a[i]["id"])
        row.update(values)

    def test_resume_preserves_one_reviewers_exact_prefix_and_rejects_holes(self):
        self.a[0]["history"] = [_answer(None, None, 20), _answer(ms=30)]
        self.a[1]["history"] = [_answer(None, None, 50)]
        prior = self.forms[0]
        self.assertEqual(resume_responses(self.tasks[0], prior), prior)
        copy = resume_responses(self.tasks[0], prior)
        copy["responses"][0]["history"].clear()
        self.assertEqual(len(self.a[0]["history"]), 2)
        for wrong in (self.forms[1], copy, prior | {"reviewer": "b"}, None):
            with self.assertRaises(WireError):
                resume_responses(self.tasks[0], wrong)

    def test_no_answers_and_one_reviewer_stay_distinguishable(self):
        empty = self.report(responses=None, reference=None)
        self.assertFalse(empty["response_digests"])
        self.assertEqual(empty["summary"]["methods"]["manual"]["unstarted"], 12)
        self.a[0]["history"] = [_answer("unknown", False)]
        self.a[1]["history"] = [_answer(None, None)]
        self.label(0, status="unknown", receipt_current=False)
        report = self.report(responses=self.forms[0])
        s = report["summary"]
        self.assertEqual((s["answer_pairs"], s["scored_pairs"], s["conflicts"]), (0, 0, 0))
        m = s["methods"]["manual"]
        self.assertEqual((m["answered"], m["skipped"], m["unstarted"], m["scored"]), (1, 1, 10, 1))
        self.assertEqual(m["errors"], 0)
        self.assertEqual(s["methods"]["assisted"]["unstarted"], 12)

    def test_conflicts_can_be_unlabelled_and_missing_answers_are_not_errors(self):
        for j in (0, 1):
            self.a[j]["history"] = [_answer()]
            self.b[j]["history"] = [_answer("unknown", False)]
        self.label(0, status="unknown")
        self.label(1, status="unknown", receipt_current=False)
        r = self.report()
        self.assertEqual(r["rows"][0]["manual"]["differences"], [])
        self.assertEqual(r["rows"][1]["manual"]["differences"], ["status", "receipt_current"])
        s = r["summary"]
        self.assertEqual((s["answer_pairs"], s["scored_pairs"], s["conflicts"]), (2, 1, 2))
        self.assertEqual(s["paired_errors"], dict(manual=1, assisted=0))
        m = s["methods"]["manual"]
        self.assertEqual(
            (
                m["errors"],
                m["status_errors"],
                m["receipt_errors"],
                m["positives"],
                m["false_positives"],
            ),
            (1, 1, 1, 1, 1),
        )

    def test_clocks_use_all_attempts_including_skips_and_even_medians(self):
        # Arithmetic fixtures only. The explicit switch tests the operator path.
        self.a[0]["history"] = [_answer(None, None, 1), _answer(ms=2), _answer("refuted", False, 4)]
        self.b[0]["history"] = [_answer(ms=5)]
        self.a[1]["history"] = [_answer(ms=3), _answer(ms=3)]
        self.b[1]["history"] = [_answer(ms=11)]
        self.b[2]["history"] = [_answer(None, None), _answer(ms=1)]
        self.a[2]["history"] = [_answer(ms=1)]
        masked = self.report()
        self.assertIsNone(masked["summary"]["reduction_bps"])
        for method in ("manual", "assisted"):
            self.assertIsNone(masked["summary"][method + "_median_us"])
        r = self.report(observed=True)
        self.assertIsNone(r["rows"][2]["manual"]["elapsed_ms"])
        self.assertEqual(r["rows"][0]["manual"]["corrections"], 1)
        self.assertEqual(r["rows"][1]["manual"]["corrections"], 0)
        s = r["summary"]
        self.assertEqual((s["timing_pairs"], s["timing_runs"]), (2, 1))
        self.assertEqual((s["manual_median_us"], s["assisted_median_us"]), (6500, 8000))
        self.assertIsNone(s["reduction_bps"])
        self.assertTrue(any("one reviewer" in w.lower() for w in s["warnings"]))
        with self.assertRaises(WireError):
            self.verify(r)
        self.assertEqual(r, self.verify(r, observed=True))

    def test_reviewer_speed_alone_cannot_generate_an_imbalance_percentage(self):
        # Fixed per-person costs. Neither method changes either person's speed.
        for i in [0, 1, 2]:
            self.a[i]["history"] = [_answer(ms=1)]
            self.b[i]["history"] = [_answer(ms=2)]
        s = self.report(observed=True)["summary"]
        self.assertEqual((s["manual_median_us"], s["assisted_median_us"]), (1000, 2000))
        self.assertIsNone(s["reduction_bps"])
        self.assertTrue(any("Uneven" in w for w in s["warnings"]))
        self.a[3]["history"] = [_answer(ms=1)]
        self.b[3]["history"] = [_answer(ms=2)]
        self.assertEqual(self.report(observed=True)["summary"]["reduction_bps"], 0)
        # Two balanced pairs with fractional-millisecond medians.
        self.a[1]["history"] = self.b[1]["history"] = []
        self.a[3]["history"] = self.b[3]["history"] = []
        self.a[0]["history"], self.b[0]["history"] = [_answer(ms=7)], [_answer(ms=5)]
        self.a[2]["history"], self.b[2]["history"] = [_answer(ms=11)], [_answer(ms=6)]
        s = self.report(observed=True)["summary"]
        self.assertEqual(s["reduction_bps"], -2308)

    def test_history_digests_bind_earlier_answers_even_if_totals_are_unchanged(self):
        self.a[0]["history"] = [_answer("unknown", False, 10), _answer(ms=30)]
        r = self.report()
        self.assertEqual(r, self.verify(r, responses=self.forms[::-1]))
        self.a[0]["history"][0]["status"] = "refuted"
        changed = self.report()
        self.assertEqual(changed["rows"], r["rows"])
        self.assertEqual(changed["summary"], r["summary"])
        self.assertNotEqual(changed["response_digests"], r["response_digests"])
        with self.assertRaises(WireError):
            self.verify(r)
        changed["summary"]["answer_pairs"] = False
        with self.assertRaises(WireError):
            self.verify(changed)

    def test_invalid_histories_do_not_lose_evidence_silently(self):
        for bad in (
            False,
            [None],
            [_answer()] * 11,
            [_answer(ms=True)],
            [_answer(ms=0)],
            [_answer(ms=86400001)],
            [_answer("okay")],
            [_answer(current=None)],
            [_answer(None, False)],
            [_answer(current=1)],
            [_answer() | dict(other=1)],
            [_answer(), _answer(None, None)],
        ):
            self.a[0]["history"] = bad
            with self.subTest(value=bad), self.assertRaises(WireError):
                self.report()

    def test_files_cannot_substitute_reviewers_frozen_samples_or_references(self):
        first = self.forms[0]
        for bad in (
            [],
            [None],
            [first, first],
            first | dict(reviewer="b"),
            first | dict(reviewer="unknown"),
            first | dict(design=self.frozen["digest"]),
            first | dict(task="0" * 64),
            first | dict(responses=self.a[:-1]),
            first | dict(responses=list(reversed(self.a))),
            first | dict(responses=[self.a[1]] + self.a[1:]),
        ):
            with self.assertRaises(WireError):
                self.report(responses=bad)
        with self.assertRaises(WireError):
            self.report(observed=1)
        with self.assertRaises(WireError):
            self.report(reference=self.ref | dict(pilot=self.digest))
        self.label(0, baseline_ms=1)
        with self.assertRaises(WireError):
            self.report()
