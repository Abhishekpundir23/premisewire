"""A verified interval may travel as an executable statement between readers."""

import json
import shutil
import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.interval.corpus import cases
from premisewire import WireError, canonical, evaluate, parse, render
from premisewire.interval_claims import MAX_STATEMENT, interval_wire, verify_interval_wire
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture

ROOT = Path(__file__).resolve().parents[1]


def host(case):
    return dict(
        case_id=case.feed["case"],
        expected=case.feed["digest"],
        opening=case.opening,
        grant=case.grant,
    )


class IntervalClaims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases()

    def test_observations_and_derived_statements_match_raw_exports(self):
        for c in self.cases:
            with self.subTest(c.key):
                program = interval_wire(c.feed, **host(c))
                if c.grant != "both":
                    self.assertIsNone(program)
                    self.assertIsNone(verify_interval_wire(None, None, **host(c)))
                    continue
                self.assertLessEqual(len(program.encode()), MAX_STATEMENT)
                self.assertEqual(
                    verify_interval_wire(program.encode(), canonical(c.feed), **host(c)), program
                )
                policy, events = parse(program)
                self.assertEqual(render(policy, events), program)
                self.assertTrue(all(c.feed["digest"] in e.evidence for e in events))
                answers = c.truth
                current = answers["current"]
                continuous = answers["continuous"]
                unchanged = (
                    "yes"
                    if set(answers.values()) == {"yes"}
                    else "no"
                    if "no" in answers.values()
                    else "unknown"
                )
                recovered = (
                    "yes"
                    if current == "yes" and continuous == "no"
                    else "no"
                    if current == "no" or continuous == "yes"
                    else "unknown"
                )
                for goal, truth in [
                    ("interval.checked", "yes"),
                    ("checks.pass", current),
                    ("checks.steady", continuous),
                    ("citation.matches", answers["citation"]),
                    ("report.unchanged", unchanged),
                    ("checks.recovered", recovered),
                ]:
                    self.assertEqual(
                        evaluate(policy, events, goal)["status"],
                        {"yes": "supported", "no": "refuted", "unknown": "unknown"}[truth],
                    )

    def test_unknown_history_keeps_binding_and_same_answers_cannot_cross_openings(self):
        outage = next(c for c in self.cases if c.scenario == "outage")
        policy, events = parse(interval_wire(outage.feed, **host(outage)))
        self.assertEqual([e.value for e in events], ["interval.checked"])
        self.assertEqual(evaluate(policy, events, "checks.pass")["status"], "unknown")
        c = next(c for c in self.cases if c.scenario == "workflow")
        first = interval_wire(c.feed, **host(c))
        later = dict(
            case=c.feed["case"],
            revision=2,
            digest=c.feed["digest"],
            fingerprint=c.feed["samples"][1]["fingerprint"],
        )
        newest = host(c) | dict(opening=later)
        self.assertNotEqual(first, interval_wire(c.feed, **newest))
        with self.assertRaises(WireError):
            verify_interval_wire(first.encode(), c.feed, **newest)
        # Identical verdicts and the same opening with a different target.
        base = build_feed(case_id=c.feed["case"], samples=c.feed["samples"][:1])
        with self.assertRaises(WireError):
            verify_interval_wire(first.encode(), base, **(host(c) | dict(expected=base["digest"])))

    def test_reject_changes_to_rules_evidence_and_claims(self):
        c = self.cases[1]
        doc = interval_wire(c.feed, **host(c))
        for proposal in (
            doc.strip().encode(),
            doc.replace("!checks.steady", "checks.steady").encode(),
            doc.replace("checks.pass & !checks.steady", "checks.pass").encode(),
            doc.replace(c.feed["digest"], "0" * 64).encode(),
            doc.encode() + b"# extra\n",
            None,
            doc,
        ):
            with self.assertRaises(WireError):
                verify_interval_wire(proposal, c.feed, **host(c))

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_both_runtimes_verify_exact_bytes_and_reject_an_edited_rule(self):
        rows = []
        for c in self.cases:
            h = host(c)
            h["caseId"] = h.pop("case_id")
            rows.append(
                [
                    canonical(c.feed) if c.grant == "both" else None,
                    h,
                    interval_wire(c.feed, **host(c)),
                ]
            )
        script = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { intervalWire, verifyIntervalWire } from './integrations/node/interval-claims.mjs';
const jobs = JSON.parse(readFileSync(0,'utf8'));
for (const [feed,host,want] of jobs) {
  assert.equal(intervalWire(feed,host),want);
  if (want === null) {
    assert.equal(verifyIntervalWire(null,null,host),null);
    continue;
  }
  assert.equal(verifyIntervalWire(Buffer.from(want),feed,host),want);
  const changed=Buffer.from(want.replace('!checks.steady','checks.steady'));
  assert.throws(()=>verifyIntervalWire(changed,feed,host));
  assert.throws(()=>verifyIntervalWire(want,feed,host));
}
console.log(jobs.length);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT,
            input=json.dumps(rows).encode(),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"91\n", b""))

    def test_send_verify_and_query_statement_cli(self):
        c = self.cases[1]
        root = Path(self.enterContext(TemporaryDirectory()))
        for name, row in [("opening", c.opening), ("feed", c.feed)]:
            (root / name).write_text(canonical(row))

        def run(*args, grant="both", stdin=b""):
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "premisewire",
                    "observer",
                    "interval",
                    root / "feed",
                    "--opening",
                    root / "opening",
                    "--case",
                    c.feed["case"],
                    "--expected",
                    c.feed["digest"],
                    "--grant",
                    grant,
                    *args,
                ],
                capture_output=True,
                input=stdin,
                timeout=15,
            )

        raw = run("--wire")
        self.assertEqual(
            (raw.returncode, raw.stderr, raw.stdout),
            (0, b"", interval_wire(c.feed, **host(c)).encode()),
        )
        good = run("--verify-wire", "-", stdin=raw.stdout)
        self.assertEqual((good.returncode, good.stdout, good.stderr), (0, raw.stdout, b""))
        for bad in (raw.stdout[:-1], b"x" * (MAX_STATEMENT + 1)):
            result = run("--verify-wire", "-", stdin=bad)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertNotIn(b"Traceback", result.stderr)
        (root / "feed").unlink()
        for flags in [("--wire",), ("--verify-wire", "missing.pw")]:
            denied = run(*flags, grant="none")
            self.assertEqual((denied.returncode, denied.stdout, denied.stderr), (1, b"", b""))

    def test_four_updates_with_failure_gap_outage_uncertainty_or_pass(self):
        case = "e" * 48

        def capture(attempt, outcome="success"):
            return _capture(350, "a" * 40, 87, attempt, "success", outcome, "success")

        first = capture(1)
        opening = dict(
            revision=1,
            case=case,
            digest=build_feed(case_id=case, samples=[first])["digest"],
            fingerprint=first["fingerprint"],
        )
        for steps in product(("pass", "fail", "pending", "outage", "skip"), repeat=4):
            samples = [first]
            attempt = 1
            for step in steps:
                if step == "outage":
                    samples.append(None)
                    continue
                # A skip is an unobserved attempt followed by an observed pass.
                attempt += 2 if step == "skip" else 1
                outcome = {"fail": "failure", "pending": "queued"}.get(step, "success")
                samples.append(capture(attempt, outcome))
            target = build_feed(case_id=case, samples=samples)
            program = interval_wire(
                target, case_id=case, expected=target["digest"], opening=opening, grant="both"
            )
            if "fail" in steps and steps[-1] in ("pass", "skip"):
                want = "supported"
            elif steps[-1] == "fail" or set(steps) == {"pass"}:
                want = "refuted"
            else:
                want = "unknown"
            self.assertEqual(evaluate(*parse(program), "checks.recovered")["status"], want, steps)
