"""A workflow rerun is a fresh snapshot, even when its answer stays the same."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical, digest, parse, receipt
from premisewire.github import capture_run, compare_runs, from_run, verify_change
from premisewire.protocol import _hash

_SHA = "b" * 40
_REQUIRED = ["Package", "Tests"]
_GOAL = "checks.pass"
_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "rerun"


def _run(attempt=1, *, run_id=19, results=("success", "success"), repo="example/shop"):
    base = f"https://github.com/{repo}/actions/runs/{run_id}"
    jobs = []
    for i, outcome in enumerate(results):
        if outcome is None:
            continue
        active = outcome in ("queued", "in_progress", "waiting")
        job_id = attempt * 100 + i
        jobs.append(
            {
                "name": _REQUIRED[i],
                "databaseId": job_id,
                "url": f"{base}/job/{job_id}",
                "status": outcome if active else "completed",
                "conclusion": "" if active else outcome,
                "steps": [{"name": "raw step text"}],
            }
        )
    complete = all(job["status"] == "completed" for job in jobs)
    conclusion = "failure" if set(results) & {"failure", "timed_out"} else "success"
    return {
        "workflowDatabaseId": 15,
        "attempt": attempt,
        "databaseId": run_id,
        "headSha": _SHA,
        "url": f"{base}/attempts/{attempt}",
        "jobs": jobs,
        "status": "completed" if complete else "in_progress",
        "conclusion": conclusion if complete else "",
    }


def _capture(run):
    return capture_run(run, _SHA, _REQUIRED)


class RunChangeTests(unittest.TestCase):
    def test_capture_matches_existing_import_and_omits_steps(self):
        raw = _run(results=("success", "timed_out"))
        before = copy.deepcopy(raw)
        capture = _capture(raw)
        policy, events = parse(from_run(raw, _SHA, _REQUIRED))
        self.assertEqual(capture["snapshot"], digest(policy, events))
        self.assertEqual(capture["receipt"], receipt(policy, events, _GOAL))
        self.assertEqual(capture["status"], "refuted")
        self.assertEqual(raw, before)
        raw["jobs"].reverse()
        raw["jobs"].append(
            {"name": "Optional", "databaseId": 22, "status": "completed", "conclusion": "failure"}
        )
        self.assertEqual(capture_run(raw, _SHA, list(reversed(_REQUIRED))), capture)
        self.assertNotIn("raw step", canonical(capture))
        self.assertNotIn("Optional", canonical(capture))

    def test_replaced_evidence_invalidates_earlier_receipt_even_when_all_pass(self):
        a, b = _capture(_run()), _capture(_run(2))
        originals = copy.deepcopy((a, b))
        result = compare_runs(a, b, earlier_receipt=a["receipt"])
        self.assertFalse(result["receipt_current"])
        self.assertNotEqual(a["receipt"]["policy"], b["receipt"]["policy"])
        self.assertFalse(result["verdict_changed"])
        self.assertEqual(result["revisit"], _REQUIRED)
        self.assertEqual(result["explanation"]["changed"], [])
        self.assertEqual(result["explanation"]["sets"], [])
        result["after"]["jobs"].clear()
        self.assertEqual((a, b), originals)
        with self.assertRaises(WireError):
            compare_runs(a, b, earlier_receipt=b["receipt"])
        stale = _capture(_run(results=("failure", "success")))
        with self.assertRaisesRegex(WireError, "stale"):
            compare_runs(a, b, earlier_receipt=stale["receipt"])

    def test_missing_never_inherits_a_pass_and_blockers_can_switch(self):
        a, b = _capture(_run()), _capture(_run(2, results=(None, "success")))
        result = compare_runs(a, b)
        self.assertEqual(result["after"]["run_conclusion"], "success")
        self.assertEqual(result["after"]["status"], "unknown")
        self.assertEqual(result["unresolved"], ["Package"])
        self.assertEqual(result["explanation"]["sets"], [["Package"]])
        a, b = (
            _capture(_run(results=("failure", "success"))),
            _capture(_run(3, results=("success", "timed_out"))),
        )
        result = compare_runs(a, b)
        self.assertEqual(result["before"]["status"], "refuted")
        self.assertFalse(result["verdict_changed"])
        self.assertEqual(result["explanation"]["changed"], _REQUIRED)
        self.assertEqual(result["blockers"], ["Tests"])
        self.assertFalse(result["receipt_current"])

    def test_pending_job_has_an_identity_without_a_claim(self):
        absent, queued, working, neutral, done = [
            _capture(_run(results=("success", s)) | {"status": "in_progress", "conclusion": None})
            for s in (None, "queued", "in_progress", "skipped", "success")
        ]
        self.assertEqual(compare_runs(queued, queued)["kind"], "replay")
        for a, b in [(absent, queued), (queued, working), (working, neutral)]:
            result = compare_runs(a, b)
            self.assertEqual(result["kind"], "update")
            self.assertTrue(result["receipt_current"])
            self.assertEqual(a["snapshot"], b["snapshot"])
            self.assertNotEqual(a["fingerprint"], b["fingerprint"])
            self.assertEqual(result["revisit"], ["Tests"])
            self.assertEqual(result["unresolved"], ["Tests"])
        self.assertFalse(compare_runs(working, done)["receipt_current"])
        for a, b in [(working, queued), (working, absent), (neutral, done), (done, working)]:
            with self.assertRaises(WireError):
                compare_runs(a, b)

    def test_different_identity_requirement_set_and_reversal_are_refused(self):
        a = _capture(_run())
        for b in (
            _capture(_run(2, run_id=20)),
            _capture(_run(2, repo="elsewhere/shop")),
            _capture(_run(2) | {"workflowDatabaseId": 11}),
            capture_run(_run(2) | {"headSha": "c" * 40}, "c" * 40, _REQUIRED),
            capture_run(_run(2), _SHA, ["Package"]),
        ):
            with self.assertRaises(WireError):
                compare_runs(a, b)
        with self.assertRaisesRegex(WireError, "reversed"):
            compare_runs(_capture(_run(3)), a)
        newer = _run(2)
        newer["jobs"][0].update(databaseId=101)
        del newer["jobs"][0]["url"]
        with self.assertRaisesRegex(WireError, "reused"):
            compare_runs(a, _capture(newer))
        queued = _run(results=("queued", "queued"))
        swapped = copy.deepcopy(queued)
        swapped["jobs"][0]["name"], swapped["jobs"][1]["name"] = reversed(_REQUIRED)
        with self.assertRaisesRegex(WireError, "identity"):
            compare_runs(_capture(queued), _capture(swapped))

    def test_invalid_and_ambiguous_attempt_exports(self):
        raw = _run()
        for patch in (
            {"headSha": "c" * 40},
            {"attempt": True},
            {"databaseId": 0},
            {"workflowDatabaseId": None},
            {"workflowDatabaseId": 2**53},
            {"url": raw["url"].split("/attempts/")[0]},
            {"url": raw["url"] + "1"},
            {"url": None},
            {"status": "queued"},
            {"conclusion": None},
            {"status": []},
            {"jobs": None},
        ):
            with self.subTest(patch=patch), self.assertRaises(WireError):
                _capture(raw | patch)
        for patch in (
            {"databaseId": True},
            {"databaseId": 101},
            {"databaseId": 2**53},
            {"name": "Tests"},
            {"url": "different"},
            {"conclusion": True},
            {"status": "in_progress", "conclusion": ""},
        ):
            changed = copy.deepcopy(raw)
            changed["jobs"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(WireError):
                _capture(changed)
        pending = _run(results=("queued", "queued"))
        pending["jobs"][0]["databaseId"] = None
        with self.assertRaises(WireError):
            _capture(pending)

    def test_recompute_even_with_rehashed_capture(self):
        a, b = _capture(_run()), _capture(_run(2))
        for field, value in (
            ("status", "unknown"),
            ("snapshot", "0" * 64),
            ("receipt", None),
            ("jobs", {"Package": None}),
            ("jobs", {"Tests": "corrupted"}),
            ("run_id", True),
            ("unexpected", 123),
        ):
            changed = b | {field: value}
            changed["fingerprint"] = _hash({k: v for k, v in changed.items() if k != "fingerprint"})
            with self.subTest(field=field), self.assertRaises(WireError):
                compare_runs(a, changed)
        changed = copy.deepcopy(b)
        changed["jobs"]["Package"]["state"] = "refuted"
        with self.assertRaises(WireError):
            compare_runs(a, changed)

    def test_pinned_handoff_requires_an_exact_replay(self):
        a, b = _capture(_run()), _capture(_run(2, results=("failure", "failure")))
        result = compare_runs(a, b)
        pins = {"before": a["fingerprint"], "after": b["fingerprint"]}
        self.assertEqual(verify_change(result, **pins), result)
        for altered in (
            {"receipt_current": True},
            {"kind": "replay"},
            {"revisit": []},
            {"before": b},
            {"explanation": result["explanation"] | {"sets": [["Tests"]]}},
            {"verdict_changed": 1},
            {"extra": 1},
        ):
            with self.assertRaises(WireError):
                verify_change(result | altered, **pins)
        for pin in (None, "abc", a["fingerprint"]):
            with self.assertRaises(WireError):
                verify_change(result, before=pins["before"], after=pin)


class RunCLI(unittest.TestCase):
    def cli(self, *args, data=None, code=0):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            input=data,
            text=True,
            capture_output=True,
            timeout=12,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        if code == 2:
            self.assertTrue(run.stderr)
            self.assertFalse(run.stdout)
        return run.stdout

    def test_sample_from_two_files_and_stdio(self):
        a, b = _EXAMPLE / "before.json", _EXAMPLE / "after.json"
        args = ("compare-github", a, b)
        report = self.cli(*args)
        self.assertEqual(report, self.cli(*args, "--fail-on-stale", code=1))
        result = json.loads(report)
        self.assertEqual(result["unresolved"], ["Package"])
        self.assertEqual(
            result["explanation"]["sets"], [["Contract tests", "Package", "Smoke tests"]]
        )
        self.assertIn("Package", self.cli(*args, "--format", "html"))
        pins = (
            "--before",
            result["before"]["fingerprint"],
            "--after",
            result["after"]["fingerprint"],
        )
        checked = json.loads(self.cli("verify-github", "-", *pins, data=report))
        self.assertTrue(checked["verified"])
        self.assertFalse(checked["receipt_current"])
        self.cli(
            "verify-github", "-", *pins, data=report.replace('"revisit":', '"hidden":'), code=2
        )
        self.cli("compare-github", "-", "-", code=2)
        self.cli(*args, "--receipt", "-", data="null", code=2)
        self.cli("compare-github", a, "-", data='{"jobs":[],"jobs":[]}', code=2)

    def test_import_replay_and_general_transition(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            flags = ("--sha", _SHA, "--require", "Package", "--require", "Tests")
            for n in (1, 2):
                raw = canonical(_run(n, results=("success", "failure" if n == 1 else "success")))
                capture = self.cli("capture-github", "-", *flags, data=raw)
                (path / f"{n}.json").write_text(capture)
                doc = self.cli("from-github", "-", *flags, data=raw)
                (path / f"{n}.pw").write_text(doc)
            earlier = self.cli("receipt", path / "1.pw", _GOAL)
            changed = json.loads(
                self.cli(
                    "compare-github",
                    path / "1.json",
                    path / "2.json",
                    "--receipt",
                    "-",
                    data=earlier,
                )
            )
            self.assertEqual(changed["explanation"]["sets"], [["Tests"]])
            self.cli("transition", path / "1.pw", path / "2.pw", _GOAL, code=2)
            other = from_run(_run(), _SHA, ["Package", "Other job"])
            self.cli("transition", path / "1.pw", "-", _GOAL, data=other, code=2)
            early = from_run(_run(results=("success", "queued")), _SHA, _REQUIRED)
            explanation = json.loads(self.cli("transition", "-", path / "1.pw", _GOAL, data=early))
            self.assertEqual(explanation["sets"], [["check.2.pass"]])
            self.assertEqual(explanation["before_snapshot"], digest(*parse(early)))
            self.assertEqual(explanation["after_snapshot"], changed["before"]["snapshot"])
            self.cli("transition", "-", "-", _GOAL, code=2)
