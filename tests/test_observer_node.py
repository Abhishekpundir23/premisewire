"""Compare the stateless Node reader and writer with the installed Python observer."""

import json
import shutil
import subprocess
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.github import capture_run
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { buildRunFeed, verifyRunFeed } from './integrations/node/observer.mjs';
const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _capture(attempt, group):
    names = ["10", "2", "__proto__", "𐀀", "Ｂ", "Tests 🧪"]
    run = dict(
        databaseId=42,
        workflowDatabaseId=15,
        attempt=attempt,
        url=f"https://github.com/example/paintbox/actions/runs/42/attempts/{attempt}",
        headSha="a" * 40,
        status="completed",
        conclusion="success",
        jobs=[
            dict(
                name=name,
                databaseId=2**53 - 1 - group * 10 - i,
                status="completed",
                conclusion="success",
            )
            for i, name in enumerate(names)
        ],
    )
    return capture_run(run, run["headSha"], names)


def _hash(value):
    return sha256(canonical(value).encode()).hexdigest()


def _unverified(samples):
    pins = [None if s is None else s["fingerprint"] for s in samples]
    kind = "premisewire/run-feed/1"
    return dict(format=kind, case="parcel", samples=samples, digest=_hash([kind, "parcel", pins]))


@unittest.skipUnless(_supported(), "Node.js 22+ required for feed verification")
class ObserverNodeTest(unittest.TestCase):
    def node(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(data),
            encoding="utf-8",
            timeout=30,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_both_directions_including_outage_and_restoration(self):
        cases = {row["id"]: row for row in demo_plan()["cases"]}
        series = {}
        for i in range(1, 10):
            case = f"run-{i:02d}"
            a, b = (cases[case + "-1"][side] for side in ("before", "after"))
            c = cases[case + "-2"]["after"]
            series[case] = [a, a, b, None, None, b, c]
        series["outage"] = [_capture(1, 0), None]
        series["unicode"] = [_capture(1, 0), _capture(2, 1)]
        inputs = []
        for case, samples in series.items():
            feed = build_feed(case_id=case, samples=samples)
            inputs.append([case, samples, canonical(feed), feed["digest"]])
        outputs = self.node(
            inputs,
            r"""
            const rows = data.map(([caseId, samples, wire, expected]) => {
              const built = buildRunFeed({caseId, samples});
              samples[0].jobs = {}; // The builder owns an independent copy.
              assert.equal(encode(built), wire);
              const head = verifyRunFeed(wire, {caseId, expected});
              const packet = new Uint8Array(Buffer.from(wire + '\n'));
              assert.deepEqual(verifyRunFeed(packet, {caseId, expected}), head);
              return [encode(built), head];
            });
            console.log(JSON.stringify(rows));
            """,
        )
        path = Path(self.enterContext(TemporaryDirectory())) / "runs.db"
        TrackedTurnStore.create(path)
        observer = RunObserver(path)
        for (case, _, _, expected), (wire, head) in zip(inputs, outputs, strict=True):
            with self.subTest(case=case):
                result = observer.apply(wire.encode(), case_id=case, expected=expected)
                self.assertEqual(result["outcome"], "advanced")
                self.assertEqual(observer.head(case_id=case), head)

    def test_rehashed_inconsistent_receipt_identity_order_and_cross_attempt_ids(self):
        a, b, c = _capture(1, 0), _capture(2, 1), _capture(3, 0)
        wrong = deepcopy(a)
        wrong["receipt"]["facts"]["job1:1"] = "0" * 64
        wrong["fingerprint"] = _hash({k: v for k, v in wrong.items() if k != "fingerprint"})
        invalid = [
            [],
            [None, a],
            [wrong],
            [a, None, _capture(1, 1)],
            [b, None, a],
            [a, b, None, c],
            [a, demo_plan()["cases"][0]["after"]],
        ]
        for samples in invalid:
            with self.assertRaises(WireError):
                build_feed(case_id="parcel", samples=samples)
        self.node(
            [_unverified(samples) for samples in invalid],
            """
            for (const {samples, ...rest} of data) {
              const options = {caseId:rest.case, expected:rest.digest};
              assert.throws(() => buildRunFeed({caseId:rest.case, samples}));
              assert.throws(() => verifyRunFeed(encode({samples, ...rest}), options));
            }
            """,
        )

    def test_canonical_encoding_independent_pins_and_limits(self):
        a = _capture(1, 0)
        feed = build_feed(case_id="parcel", samples=[a])
        self.node(
            [feed, _unverified([a, a]), _unverified([a, None, None])],
            r"""
            const [feed, repeated, outages] = data;
            const caseId = feed.case, expected = feed.digest, wire = encode(feed);
            const verify = (raw, options={}) => verifyRunFeed(raw, {caseId, expected, ...options});
            for (const raw of [
              feed, null, 'null', ' ' + wire, wire + '\n\n', wire + '\r\n',
              Buffer.from('\uFEFF' + wire), Buffer.from([255]), Buffer.alloc(8*1024*1024+1),
              '{"case":"parcel",' + wire.slice(1), JSON.stringify(feed),
              wire.replace('"attempt":1', '"attempt":1.0'), encode({...feed, extra: true}),
            ]) assert.throws(() => verify(raw));
            for (const candidate of [repeated, outages]) {
              assert.throws(() => verify(encode(candidate), {expected:candidate.digest}));
            }
            assert.throws(() => verify(wire, {caseId:'other'}));
            assert.throws(() => verify(wire, {expected:undefined}));
            assert.throws(() => verify(wire, {expected:'0'.repeat(64)}));
            const forged = {...feed, digest:'0'.repeat(64)};
            assert.throws(() => verify(encode(forged), {expected:forged.digest}));
            const samples = Array(256).fill(feed.samples[0]);
            assert.deepEqual(buildRunFeed({caseId, samples}), feed);
            assert.throws(() => buildRunFeed({caseId, samples:[...samples, null]}));
            assert.throws(() => buildRunFeed({caseId:'Invalid', samples:feed.samples}));
            """,
        )
