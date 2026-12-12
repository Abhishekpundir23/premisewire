"""A second runtime checks receipt chains and correction routes without the source reports."""

import hashlib
import itertools
import json
import shutil
import subprocess
import unittest
from copy import deepcopy
from pathlib import Path

from premisewire import canonical, capture_network, trace_network

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_EXAMPLE = _ROOT / "examples" / "network"
_BEFORE = (_EXAMPLE / "before.pwn").read_text(encoding="utf-8")
_AFTER = (_EXAMPLE / "after.pwn").read_text(encoding="utf-8")
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { verifyTrace } from './integrations/node/verify-trace.mjs';
    const cases = JSON.parse(readFileSync(0, 'utf8'));
    for (const [index, [text, first, last, valid]] of cases.entries()) {
        const wire = Buffer.from(text);
        if (valid) {
            assert.deepEqual(verifyTrace(wire, first, last), JSON.parse(text));
            assert.deepEqual(verifyTrace(text, first, last), JSON.parse(text));
        } else {
            assert.throws(() => verifyTrace(wire, first, last), 'case ' + index);
        }
    }
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _hash(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _trusted(before, after, missing=()):
    report = trace_network(before, after, unavailable=missing)
    start = capture_network(before)
    end = capture_network(after, unavailable=missing)
    return canonical(report), start["fingerprint"], end["fingerprint"], True


def _repin(report):
    for capture in (report["before"], report["after"]):
        capture["fingerprint"] = _hash({k: v for k, v in capture.items() if k != "fingerprint"})
    return canonical(report), report["before"]["fingerprint"], report["after"]["fingerprint"], False


@unittest.skipUnless(_supported(), "Node.js 22+ required for the trace verifier")
class NodeTraceTest(unittest.TestCase):
    def check_cases(self, cases, extra=""):
        run = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + extra],
            input=json.dumps(cases),
            encoding="utf-8",
            cwd=_ROOT,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_diamond_and_all_64_availability_patterns(self):
        # A local replacement meets a change arriving by two paths at the coordinator.
        latest = _AFTER.replace(
            "node release ",
            'lab:2 - lab:1 "Superseded"\nlab:3 + device.pass "Retested"\nnode release ',
        )
        ids = sorted(capture_network(_BEFORE)["nodes"])
        self.assertEqual(len(ids), 6)
        cases = [_trusted(_BEFORE, _AFTER), _trusted(_AFTER, _AFTER)]
        for mask in itertools.product((False, True), repeat=len(ids)):
            absent = [name for name, unavailable in zip(ids, mask, strict=True) if unavailable]
            cases.append(_trusted(_BEFORE, latest, absent))
        self.check_cases(cases)

    def test_same_verdict_conflict_unknown_and_object_member_names(self):
        root = """network 1 parcel.2
node constructor passed
wire 1 producer
source ci passed
ci:1 + passed "Passed"
"""
        child = """node a-1 ok
use constructor as constructor
wire 1 receiver
rule allow ok <- constructor
rule block !ok <- !constructor
"""
        retract = 'ci:2 - ci:1 "Withdraw"\n'
        self.check_cases(
            [
                _trusted(root + child, root + action + child)
                for action in (
                    retract,
                    retract + 'ci:3 + passed "Fresh pass"\n',
                    'ci:2 + !passed "Contrary observation"\n',
                    retract + 'ci:3 + !passed "Failed"\n',
                )
            ]
        )

    def test_wrong_pins_altered_routes_and_noncanonical_messages(self):
        raw, first, last, _ = _trusted(_BEFORE, _AFTER, ["qa"])
        cases = [(raw + "\n", first, last, True), (raw, last, first, False)]
        for text in [
            '{"after":null,' + raw[1:],
            "\ufeff" + raw,
            " " + raw,
            raw + "\r\n",
            raw + "\n\n",
        ]:
            cases.append((text, first, last, False))
        received = json.loads(raw)
        for path, value in [
            (("after", "nodes", "release", "snapshot"), "0" * 64),
            (("nodes", "coordinator", "origins"), ["qa"]),
            (("nodes", "coordinator", "via"), ["release"]),
            (("nodes", "release", "local_changed"), 0),
            (("nodes", "qa", "missing"), []),
            (("nodes", "qa", "state"), "renew"),
            (("review",), []),
            (("blocked",), []),
            (("approve",), True),
        ]:
            changed = deepcopy(received)
            item = changed
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            self.assertNotEqual(canonical(changed), raw)
            cases.append((canonical(changed), first, last, False))
        self.check_cases(
            cases,
            """
            const [raw, first, last] = cases[0];
            assert.throws(() => verifyTrace(raw));
            assert.throws(() => verifyTrace(JSON.parse(raw), first, last));
            assert.throws(() => verifyTrace(raw, first, '0'.repeat(64)));
            assert.throws(() => verifyTrace(Buffer.from([0xff]), first, last));
            assert.throws(() => verifyTrace(Buffer.alloc(8 * 1024 * 1024 + 1), first, last));
            """,
        )

    def test_rehashed_captures_still_need_correct_links_and_receipts(self):
        # In a replay, identical edits on both sides would leave every routing field intact.
        replay = trace_network(_BEFORE, _BEFORE)
        cases = []
        for name, patch in [
            ("build", {"uses": {"self": "coordinator"}}),
            ("build", {"uses": {"ghost": "absent"}}),
            ("build", {"local": None}),
            ("build", {"status": None, "receipt": None}),
            ("release", {"uses": {"verified": "build", "also": "build"}}),
            ("release", {"policy": "0" * 64}),
            ("release", {"extra": True}),
            ("qa", {"status": "unknown"}),
            ("coordinator", {"receipt": "0" * 64}),
        ]:
            bad = deepcopy(replay)
            for side in ("before", "after"):
                bad[side]["nodes"][name].update(patch)
            cases.append(_repin(bad))
        self.check_cases(cases)

    def test_consistency_checks_survive_rehashing(self):
        source = "network 1 demo\nnode build ok\nwire 1 release\nsource ci ok\n"
        valid = trace_network(source, source + 'ci:1 + ok "Pass"')
        unchanged = deepcopy(valid)
        old = valid["before"]["nodes"]["build"]
        unchanged["after"]["nodes"]["build"]["snapshot"] = old["snapshot"]
        # An unchanged set of relevant facts cannot produce a different verdict.
        # Rehash even the receipt to isolate the consistency check.
        inconsistent = deepcopy(valid)
        new = inconsistent["after"]["nodes"]["build"]
        new["local"] = old["local"]
        new["receipt"] = _hash(
            [
                "premisewire/decision/1",
                "demo",
                "build",
                new["policy"],
                "ok",
                new["local"],
                new["status"],
                {},
            ]
        )
        inconsistent["nodes"]["build"].update(local_changed=False, origins=[])
        self.check_cases([_repin(unchanged), _repin(inconsistent)])

    def test_individually_valid_pins_must_have_matching_bindings(self):
        cases = []
        for other in (
            _AFTER.replace("parcel.42", "parcel.43"),
            _AFTER.replace("ci.42", "ci.43"),
            _AFTER.replace("node build checks.pass", "node build notes"),
            _AFTER.replace("use docs as guide", "use qa as guide"),
        ):
            report = trace_network(_BEFORE, _AFTER)
            report["after"] = capture_network(other)
            cases.append(_repin(report))
        self.check_cases(cases)
