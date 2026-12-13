"""Denominators, byte accounting and independent checks of evidence sufficiency."""

import unittest
from collections import Counter

from experiments.challenge import _minimum, _pinned_delta, benchmark
from premisewire import WireError, canonical
from premisewire.pilot_demo import demo_plan


class ChallengeStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = benchmark(details=True)

    def test_fixture_and_generated_coverage(self):
        self.assertTrue(self.study["synthetic"])
        self.assertEqual(
            self.study["pilot"], "8517d3d7e36d664733f8b9c833fd803886495f870e0c726edfd108061c3a9fc1"
        )
        fixture, generated = self.study["fixture"], self.study["generated"]
        self.assertEqual((fixture["pairs"], fixture["reruns"], fixture["updates"]), (18, 9, 9))
        self.assertEqual(
            (generated["pairs"], generated["reruns"], generated["updates"]), (128, 64, 64)
        )
        sizes = Counter((c["jobs"], c["rerun"]) for c in self.study["details"]["generated"])
        self.assertEqual(sizes, {(n, rerun): 4 for n in range(1, 17) for rerun in (False, True)})
        for name, expected in (("fixture", 18), ("generated", 32)):
            tiny = [c for c in self.study["details"][name] if c["jobs"] <= 4]
            self.assertEqual(
                self.study[name]["exhaustive"],
                dict(
                    pairs=expected,
                    queries=3 * expected,
                    subsets=sum(2 ** c["changed"] for c in tiny),
                    worlds=sum(4 ** c["changed"] for c in tiny),
                ),
            )

    def test_observed_job_costs_on_the_fixed_key(self):
        panels = self.study["fixture"]["panels"]
        for scope, corrected, requested, request, reply, all_changes in (
            ("status", 10, 21, 3025, 4647, 7816),
            ("receipt_current", 14, 7, 3067, 4192, 7878),
            ("both", 14, 22, 3440, 4680, 8230),
        ):
            panel = panels[scope]
            self.assertEqual(panel["counts"]["corrected"], corrected)
            self.assertEqual(panel["rows"], dict(full=72, changed=25, requested=requested))
            sizes = panel["bytes"]
            self.assertEqual((sizes["request"], sizes["reply"]), (request, reply))
            self.assertEqual(sizes["all_changes"], all_changes)
            self.assertEqual(
                (sizes["full"], sizes["after_only"], sizes["bare_delta"]), (31288, 15819, 968)
            )

    def test_scope_tradeoffs_and_counterfactual_costs(self):
        for name in ("fixture", "generated"):
            dataset = self.study[name]
            for scope, panel in dataset["panels"].items():
                counts, sizes = panel["counts"], panel["bytes"]
                self.assertEqual(counts["agreed"] + counts["corrected"], dataset["pairs"])
                self.assertEqual(counts["unavailable_withheld"], dataset["pairs"])
                self.assertEqual(sizes["exchange"], sizes["request"] + sizes["reply"])
                self.assertEqual(sizes["all_changes"], sizes["all_request"] + sizes["all_reply"])
                self.assertLess(sizes["bare_delta"], sizes["exchange"])
                self.assertLess(sizes["bare_delta"], sizes["pinned_delta"])
                self.assertEqual(sizes["pinned_delta"], 1357 if name == "fixture" else 32246)
                self.assertEqual(
                    sum(c["pinned_delta_bytes"] for c in self.study["details"][name]),
                    sizes["pinned_delta"],
                )
                self.assertLess(sizes["exchange"], sizes["all_changes"])
                self.assertLess(sizes["all_changes"], sizes["after_only"])
                for case in self.study["details"][name]:
                    q = case["queries"][scope]
                    exchange = q["request_bytes"] + q["reply_bytes"]
                    all_changed = q["all_request_bytes"] + q["all_reply_bytes"]
                    self.assertEqual(exchange == all_changed, len(q["ask"]) == case["changed"])
                    if scope == "receipt_current" and case["rerun"]:
                        self.assertEqual(q["ask"], [])
                        self.assertEqual(q["answer"], {"receipt_current": False})

    def test_supersession_is_stricter_than_answer_change(self):
        panels = self.study["fixture"]["panels"]
        for scope, changed in (("status", 6), ("receipt_current", 3), ("both", 7)):
            late = panels[scope]["late"]
            self.assertEqual((late["superseded"], late["changed_answers"]), (9, changed))
            methods = late["methods"]
            self.assertEqual(methods["anchored"], methods["fingerprint"])
            self.assertEqual(methods["anchored"], methods["pinned_delta"])
            self.assertEqual(methods["anchored"]["missed_superseded"], 0)
            self.assertEqual(methods["anchored"]["same_answer_escalations"], 9 - changed)
            self.assertEqual(methods["blind"]["missed_answer_changes"], changed)
        status_only = panels["both"]["late"]["methods"]["status_only"]
        self.assertEqual(status_only["missed_superseded"], 3)
        self.assertEqual(status_only["missed_answer_changes"], 1)

    def test_pinned_delta_rejects_changed_rows_and_stale_or_missing_pins(self):
        pairs = {case["id"]: case for case in demo_plan()["cases"]}
        before = pairs["run-01-1"]["before"]
        after = pairs["run-01-1"]["after"]
        latest = pairs["run-01-2"]["after"]
        job = after["jobs"]["Tests"]["id"]
        delta = [1, "completed", "failure", 2, [[job, "completed", "failure"]]]
        wire = canonical(delta).encode()
        pin = after["fingerprint"]
        self.assertEqual(_pinned_delta(before, wire, pin), after)
        for stale in (None, latest["fingerprint"], before["fingerprint"]):
            with self.assertRaisesRegex(WireError, "fingerprint"):
                _pinned_delta(before, wire, stale)
        for change in (
            [1, "completed", "success", *delta[3:]],
            [*delta[:4], [[job, "completed", "timed_out"]]],
            [*delta[:3], 0, delta[4]],
        ):
            with self.assertRaises(WireError):
                _pinned_delta(before, canonical(change), pin)
        # An unrelated workflow conclusion changes the pin with no job delta.
        row = pairs["run-02-1"]
        quiet = canonical([1, "completed", "failure", 0, []])
        self.assertEqual(
            _pinned_delta(row["before"], quiet, row["after"]["fingerprint"]), row["after"]
        )

    def test_binary_counts_separate_selection_from_packing(self):
        expected = {
            "fixture": (2503, {"both": 2467, "status": 2458, "receipt_current": 2340}),
            "generated": (24333, {"both": 20618, "status": 20618, "receipt_current": 16912}),
        }
        for name, (every, scopes) in expected.items():
            for scope, total in scopes.items():
                panel = self.study[name]["panels"][scope]
                cost = panel["binary_bytes"]
                self.assertEqual(cost["exchange"], total)
                self.assertEqual(cost["request"] + cost["reply"], total)
                self.assertEqual(cost["all_changes"], every)
                self.assertEqual(cost["all_request"] + cost["all_reply"], every)
                # A fixed two-byte job mask makes request cost independent of row count.
                self.assertEqual(cost["request"], cost["all_request"])
                self.assertLess(cost["exchange"], panel["bytes"]["exchange"])
                rows = [case["queries"][scope] for case in self.study["details"][name]]
                self.assertEqual(sum(q["binary_bytes"]["exchange"] for q in rows), total)
        widths = self.study["by_width"]
        self.assertEqual(set(widths), {str(i) for i in range(1, 17)})
        for scope, panel in self.study["generated"]["panels"].items():
            for metric in ("rows", "bytes", "binary_bytes", "counts"):
                summed = Counter()
                for group in widths.values():
                    self.assertEqual(group["pairs"], 8)
                    summed.update(group["panels"][scope][metric])
                self.assertEqual(summed, panel[metric])

    def test_exhaustive_resolves_the_answer_not_just_a_counterexample(self):
        fail, success, pending = (
            [i, "completed", s] for i, s in enumerate(("failure", "success", "skipped"), 1)
        )
        # A known, unchanged failure fixes the status without a question.
        # Proving no new decisive evidence still needs every changed row.
        best, _, _ = _minimum([fail, pending, pending], [1, 2], False)
        self.assertEqual(best, {"status": [()], "receipt_current": [(1, 2)], "both": [(1, 2)]})
        # A second attempt expires the citation immediately. One known
        # non-success cannot separate refutation from lack of evidence.
        best, _, _ = _minimum([success, pending], [0, 1], True)
        self.assertEqual(best, {"status": [(0, 1)], "receipt_current": [()], "both": [(0, 1)]})
        # Two failures supply alternative one-row witnesses.
        best, _, _ = _minimum([fail, success, fail], [0, 1, 2], False)
        self.assertEqual(best["both"], [(0,), (2,)])
        self.assertEqual(best["receipt_current"], [(0,), (1,), (2,)])
