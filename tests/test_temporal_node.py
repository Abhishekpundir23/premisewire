"""Check historical acceptance and present reliance across Python and Node."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.temporal.cases import cases
from premisewire import (
    ReplyInbox,
    assess_acceptance,
    canonical,
    capture_network,
    issue_reply,
    trace_network,
)

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_DIR = _ROOT / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_CONFLICT = _BEFORE.replace("node qa", 'ci:2 + !checks.pass "Contradictory result"\nnode qa')
_UNKNOWN = _BEFORE.replace("node qa", 'ci:2 - ci:1 "Withdrawn"\nnode qa')
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { assessAcceptance } from './integrations/node/temporal.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _example(node, reviewed, accepted, latest, missing=(), before=_BEFORE, restored=False):
    with TemporaryDirectory() as tmp:
        authority = ReplyInbox(Path(tmp) / "authority")
        review = dict(before=before, reviewed=reviewed, node=node, request="review-29")
        authority.publish(before, expected_revision=0)
        checked = authority.publish(reviewed, expected_revision=1)
        authority.register(**review, authority="builds", archive="desk")
        saved = authority.publish(accepted, expected_revision=checked["revision"])
        wire = canonical(
            authority.deliver(issue_reply(**review), request="review-29")["acceptance"]
        )
        args = [
            wire,
            canonical(trace_network(before, reviewed)),
            canonical(trace_network(before, accepted)),
            capture_network(before)["fingerprint"],
            checked["snapshot"],
            saved["snapshot"],
            node,
            "review-29",
            "builds",
            "desk",
            saved["revision"],
        ]
        if latest is None:
            args.extend([None, None, None])
        else:
            previous = saved
            if restored:
                previous = authority.publish(
                    accepted, expected_revision=saved["revision"], unavailable=[node]
                )
            head = authority.publish(
                latest, expected_revision=previous["revision"], unavailable=missing
            )
            args.extend(
                [
                    canonical(trace_network(before, latest, unavailable=missing)),
                    head["snapshot"],
                    head["revision"],
                ]
            )
        trusted = dict(
            **review,
            accepted=accepted,
            revision=saved["revision"],
            authority="builds",
            destination="desk",
            latest=latest,
            latest_revision=args[-1],
            latest_unavailable=missing,
        )
        return args, trusted


@unittest.skipUnless(_supported(), "Node.js 22+ required for assessment verification")
class TemporalNodeTest(unittest.TestCase):
    def check(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + script],
            input=canonical(data),
            cwd=_ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_historical_and_present_checks_match_python(self):
        rows = []
        for case in (
            ("qa", _REVIEWED, _REVIEWED, _REVIEWED),
            ("qa", _REVIEWED, _REVIEWED, _LATEST),
            ("support", _REVIEWED, _LATEST, _LATEST),
            ("support", _REVIEWED, _REVIEWED, _LATEST, ["build"]),
            ("release", _REVIEWED, _REVIEWED, _LATEST),
            ("release", _BEFORE, _BEFORE, _REVIEWED),
            ("build", _BEFORE, _BEFORE, _CONFLICT),
            ("build", _BEFORE, _BEFORE, _UNKNOWN),
            ("build", _CONFLICT, _CONFLICT, _CONFLICT),
            ("build", _UNKNOWN, _UNKNOWN, _UNKNOWN),
            ("coordinator", _REVIEWED, _REVIEWED, _LATEST, ["qa", "build", "docs"]),
            ("qa", _REVIEWED, _REVIEWED, None),
        ):
            args, trusted = _example(*case)
            rows.append([args, assess_acceptance(args[0], **trusted)])
        self.assertEqual(
            {row["now"]["decision"] for _, row in rows}, {"wait", "reject", "refresh", "rely"}
        )
        self.check(
            rows,
            r"""
            for (const [args, expected] of data) {
              assert.deepEqual(assessAcceptance(...args), expected);
              const bytes = args.map((value, i) => [0, 1, 2, 11].includes(i) && value !== null
                ? new Uint8Array(Buffer.from(value + '\n')) : value);
              assert.equal(JSON.stringify(assessAcceptance(...bytes)), JSON.stringify(expected));
            }
            """,
        )

    def test_study_assessments_match_independent_labels_and_python(self):
        rows = []
        for case in cases():
            args, trusted = _example(
                case["node"],
                case["reviewed"],
                case["accepted"],
                case["latest"],
                case["unavailable"],
                case["before"],
                case["restored"],
            )
            with self.subTest(key=case["key"]):
                report = assess_acceptance(args[0], **trusted)
                self.assertEqual(report["at_acceptance"]["decision"], case["historical"])
                self.assertEqual(report["now"]["decision"], case["current"])
                rows.append([args, report])
        self.assertTrue(rows)
        self.check(
            rows,
            """
            for (const [args, expected] of data) {
              assert.deepEqual(assessAcceptance(...args), expected);
            }
            """,
        )

    def test_rollback_partial_outage_and_altered_records_fail_closed(self):
        args, _ = _example("qa", _REVIEWED, _REVIEWED, _LATEST)
        self.check(
            args,
            r"""
            const old = data.slice(0, 11);
            const [trace, pin, revision] = data.slice(11);
            assert.equal(assessAcceptance(...data).now.decision, 'refresh');
            assert.equal(assessAcceptance(...old, data[2], data[5], data[10]).now.decision, 'rely');
            const down = assessAcceptance(...old, null, null, null);
            assert.equal(down.at_acceptance.decision, 'rely');
            assert.deepEqual(down.now, {availability:'authority_unreachable', decision:'wait',
              missing:[], revision:null, same_evidence:null, snapshot:null, status:null});
            for (const tail of [[], [null], [null, null], [null, pin, revision],
                                [trace, null, revision], [trace, pin, null], [trace, data[5], revision],
                                ['{}', pin, revision], [trace, pin, data[10]],
                                [data[2], data[5], data[10] - 1]]) {
              assert.throws(() => assessAcceptance(...old, ...tail));
            }
            for (const invalid of [true, '3', 3.1, 2 ** 53, undefined]) {
              assert.throws(() => assessAcceptance(...old, trace, pin, invalid));
            }
            for (const wire of [old[0] + '\n\n', JSON.parse(old[0]), ' ' + old[0], Buffer.from([0xff])]) {
              assert.throws(() => assessAcceptance(wire, ...old.slice(1), null, null, null));
            }
            """,
        )
