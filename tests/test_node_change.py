"""A Node consumer verifies Python's canonical reports using two external pins."""

import itertools
import json
import shutil
import subprocess
import unittest
from copy import deepcopy
from pathlib import Path

from premisewire import canonical
from premisewire.github import capture_run, compare_runs

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_RUNNER = """
    import { verifyChange } from './integrations/node/verify-change.mjs';
    import { readFileSync } from 'node:fs';
    import assert from 'node:assert/strict';
    const cases = JSON.parse(readFileSync(0, 'utf8'));
    for (const [raw, before, after, accept] of cases) {
        const wire = Buffer.from(raw);
        if (accept) {
            assert.deepEqual(verifyChange(wire, before, after), JSON.parse(raw));
            assert.deepEqual(verifyChange(raw, before, after), JSON.parse(raw));
        } else {
            assert.throws(() => verifyChange(wire, before, after));
        }
    }
"""


def _capture(results, attempt, *, start=None, workflow=42):
    jobs = []
    for i, (name, outcome) in enumerate(sorted(results.items())):
        if outcome == "missing":
            continue
        active = outcome in ("queued", "in_progress")
        jobs.append(
            dict(
                databaseId=(start or 100 * attempt) + i,
                name=name,
                status=outcome if active else "completed",
                conclusion=None if active else outcome,
            )
        )
    active = any(job["status"] != "completed" for job in jobs)
    run = {
        "databaseId": 18,
        "attempt": attempt,
        "headSha": "b" * 40,
        "url": f"https://github.com/example/app/actions/runs/18/attempts/{attempt}",
        "workflowDatabaseId": workflow,
        "status": "in_progress" if active else "completed",
        "conclusion": None if active else "failure" if "failure" in results.values() else "success",
        "jobs": jobs,
    }
    return capture_run(run, run["headSha"], list(results))


def _case(before, after, *, raw=None, accept=True):
    wire = canonical(compare_runs(before, after)) if raw is None else raw
    return wire, before["fingerprint"], after["fingerprint"], accept


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for the change verifier")
class ChangeTest(unittest.TestCase):
    def check_cases(self, cases, extra=""):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + extra],
            input=json.dumps(cases),
            cwd=_ROOT,
            encoding="utf-8",
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_729_pairs_of_three_job_states(self):
        outcomes = ("success", "failure", "missing")
        rows = [
            dict(zip("abc", values, strict=True))
            for values in itertools.product(outcomes, repeat=3)
        ]
        old = [_capture(results, 1) for results in rows]
        new = [_capture(results, 2) for results in rows]
        self.check_cases([_case(a, b) for a in old for b in new])

    def test_unicode_order_integer_keys_and_truncated_ties(self):
        names = [
            "2",
            "10",
            "Ａ",
            "🌼",
            "é",
            "e\u0301",
            "__proto__",
            "constructor",
            "a b",
            "ऋ",
            "ש",
            "日",
            "💻",
            "ß",
            "中",
            "😎",
        ]
        before = _capture(dict.fromkeys(names, "success"), 1)
        after = _capture(dict.fromkeys(names, "timed_out"), 2)
        report = compare_runs(before, after)
        self.assertEqual(report["explanation"]["total"], 16)
        self.assertTrue(report["explanation"]["truncated"])
        incorrect = deepcopy(report)
        incorrect["explanation"]["sets"] = [[name] for name in sorted(names)[:8]]
        self.assertNotEqual(incorrect, report)
        # Tie among changes that also require clearing two earlier failures.
        failed = _capture(dict.fromkeys(names, "success") | {"2": "failure", "日": "failure"}, 1)
        pending = _capture(dict.fromkeys(names, "queued") | {"2": "success", "日": "success"}, 2)
        self.check_cases(
            [
                _case(failed, pending),
                _case(before, after, raw=canonical(report) + "\n"),
                _case(before, after, raw=canonical(incorrect), accept=False),
            ]
        )

    def test_progress_replay_new_evidence_and_unresolved_results(self):
        queued = _capture({"api": "queued", "lint": "missing"}, 1)
        running = _capture({"api": "in_progress", "lint": "success"}, 1)
        success = _capture({"api": "success", "lint": "success"}, 1)
        repeated = _capture({"api": "success", "lint": "success"}, 2)
        skipped = _capture({"api": "skipped", "lint": "cancelled"}, 3)
        self.assertFalse(compare_runs(success, repeated)["receipt_current"])
        self.check_cases(
            [
                _case(queued, queued),
                _case(queued, running),
                _case(running, success),
                _case(success, repeated),
                _case(repeated, skipped),
            ]
        )

    def test_tampering_bad_pins_and_noncanonical_wire(self):
        first = _capture({"a": "failure", "b": "failure"}, 1)
        second = _capture({"a": "success", "b": "success"}, 2)
        report = compare_runs(first, second)
        wire = canonical(report)
        cases = [_case(second, first, raw=wire, accept=False)]
        for bad in (
            '{"after":null,' + wire[1:],
            wire + "\n\n",
            wire + "\r\n",
            " " + wire,
            "\ufeff" + wire,
        ):
            cases.append(_case(first, second, raw=bad, accept=False))
        for path, value in [
            (("after", "jobs", "a", "id"), 777),
            (("after", "receipt", "status"), "unknown"),
            (("before", "status"), "supported"),
            (("before", "fingerprint"), "a" * 64),
            (("explanation", "sets"), [["a"]]),
            (("explanation", "minimum"), False),
            (("kind",), "replay"),
            (("receipt_current",), True),
            (("verdict_changed",), False),
            (("revisit",), []),
            (("blockers",), ["b"]),
            (("unresolved",), ["a"]),
            (("approve",), True),
        ]:
            bad = deepcopy(report)
            target = bad
            for field in path[:-1]:
                target = target[field]
            target[path[-1]] = value
            cases.append(_case(first, second, raw=canonical(bad), accept=False))
        self.check_cases(
            cases,
            """
            const [raw, before, after] = cases[0];
            assert.throws(() => verifyChange(raw));
            assert.throws(() => verifyChange(raw, after, '0'.repeat(64)));
            assert.throws(() => verifyChange(JSON.parse(raw), after, before));
            const bytes = Buffer.concat([Buffer.from(raw), Buffer.from([0xff])]);
            assert.throws(() => verifyChange(bytes, after, before));
        """,
        )

    def test_individually_pinned_captures_can_be_incompatible(self):
        base = _capture({"api": "success"}, 1)
        next_run = _capture({"api": "success"}, 2)
        valid = compare_runs(base, next_run)
        # Replays with a different workflow or an unchanged ID in another
        # attempt otherwise have exactly the same fields as these comparisons.
        cases = []
        for a, b in [
            (base, _capture({"api": "success"}, 2, workflow=12)),
            (base, _capture({"other": "success"}, 2)),
            (base, _capture({"api": "success"}, 2, start=100)),
            (next_run, base),
            (base, _capture({"api": "in_progress"}, 1)),
            (_capture({"api": "in_progress"}, 1), _capture({"api": "queued"}, 1)),
        ]:
            bad = valid | {"before": a, "after": b}
            cases.append(_case(a, b, raw=canonical(bad), accept=False))
        self.check_cases(cases)
