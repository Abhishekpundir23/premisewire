"""Portable reports explain a validated capture pair without embedding job logs."""

import copy
import unittest
from html import escape

from premisewire.github import capture_run, compare_runs
from premisewire.run_report import render_report


def _capture(attempt, required, outcomes, conclusion="success"):
    jobs = [
        {
            "databaseId": attempt * 100 + i,
            "name": name,
            "status": "completed" if outcome else "in_progress",
            "conclusion": outcome,
            "steps": [{"name": "private step"}],
        }
        for i, (name, outcome) in enumerate(outcomes.items(), 1)
    ]
    run = {
        "url": f"https://github.com/shop/build/actions/runs/42/attempts/{attempt}",
        "headSha": "a" * 40,
        "databaseId": 42,
        "attempt": attempt,
        "workflowDatabaseId": 55,
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
        "jobs": jobs,
    }
    return capture_run(run, run["headSha"], required)


class ReportTest(unittest.TestCase):
    def test_joint_correction_is_hypothetical_and_offline(self):
        name = '<script>bad("&")</script> $summary'
        names = [name, "Unit"]
        before = _capture(1, names, {name: "timed_out", "Unit": "failure"}, "failure")
        after = _capture(
            2, names, {name: "success", "Unit": "success", "Optional": "failure"}, "failure"
        )
        comparison = compare_runs(before, after)
        original = copy.deepcopy(comparison)
        html = render_report(comparison)
        self.assertEqual(comparison, original)
        self.assertEqual(html, render_report(comparison))
        for snapshot in (before, after):
            for key in ("sha", "fingerprint", "snapshot", "repository"):
                self.assertIn(snapshot[key], html)
        for key in (
            "Refuted",
            "Supported",
            ">Stale</strong>",
            "Timed out",
            "Failure",
            "All required jobs passed.",
            "Whole workflow · Failure",
            "hypothetical",
            "fewest changes",
            "2 to revisit",
            "101",
            "202",
        ):
            self.assertIn(key, html)
        self.assertEqual(html.count("<li>"), 1)
        self.assertIn(" + ", html)
        self.assertEqual(html.count(escape(name)), 2)
        for forbidden in (
            "<script",
            " src=",
            " href=",
            "url(",
            "https:",
            "private step",
            "Optional",
        ):
            self.assertNotIn(forbidden, html)
        self.assertIn("default-src 'none'", html)

    def test_partial_rerun_and_same_verdict_new_evidence(self):
        names = ["Backend", "UI", "Docs"]
        jobs = dict.fromkeys(names, "success")
        old = _capture(1, names, jobs)
        rerun = _capture(2, names, {"Backend": "success", "UI": None}, None)
        html = render_report(compare_runs(old, rerun))
        for text in ("In progress", "Missing now", "Unknown", "2 unresolved", "New job ID"):
            self.assertIn(text, html)
        new = _capture(2, names, jobs)
        html = render_report(compare_runs(old, new))
        self.assertIn(">Stale</strong>", html)
        self.assertEqual(html.count("New job ID"), 3)
        self.assertNotIn("hypothetical", html)
        replay = render_report(compare_runs(new, new))
        self.assertIn(">Current</strong>", replay)
        self.assertIn("0 to revisit", replay)
        self.assertNotIn(">Stale</strong>", replay)

    def test_missing_after_success_and_same_attempt_progress(self):
        names = ["package & docs", "integration"]
        old = _capture(1, names, dict.fromkeys(names, "success"))
        missing = _capture(2, names, {"integration": "success"})
        html = render_report(compare_runs(old, missing))
        self.assertIn("This attempt has no result for <bdi>package &amp; docs</bdi>.", html)
        self.assertIn("Whole workflow · Success", html)
        running = _capture(3, names, {"integration": None}, None)
        done = _capture(
            3, names, {"integration": "timed_out", "package & docs": "success"}, "failure"
        )
        html = render_report(compare_runs(running, done))
        self.assertIn("Same attempt", html)
        self.assertIn("<bdi>integration</bdi> timed out.", html)
        self.assertIn("Now reported", html)
        self.assertIn("The recorded evidence changed.", html)

    def test_multiple_possible_causes_and_truncation(self):
        names = [f"matrix-{i}" for i in range(10)]
        before = _capture(1, names, dict.fromkeys(names, "success"))
        after = _capture(2, names, dict.fromkeys(names, "failure"), "failure")
        html = render_report(compare_runs(before, after))
        self.assertIn("10 required jobs failed.", html)
        self.assertIn("Showing 8 of 10 groups.", html)
        self.assertEqual(html.count("<li>"), 8)
