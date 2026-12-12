"""Cross-runtime wire vectors. Launch a real JavaScript producer without npm."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from premisewire import cursor, digest, evaluate, load_packet, packet, parse, policy_id

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_POLICY, _ = parse("wire 1 interop\nsource ci tests.pass build.ready\nsource qa tests.pass")


def _supported():
    if _NODE is None:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for the writer integration")
class WriterTests(unittest.TestCase):
    def run_node(self, code, **payload):
        config = {"policy": policy_id(_POLICY), "agent": "ci", "sources": _POLICY.sources}
        prelude = """
            import { Writer } from './integrations/node/writer.mjs';
            import { readFileSync } from 'node:fs';
            import assert from 'node:assert/strict';
            const {config, data} = JSON.parse(readFileSync(0, 'utf8'));
            const writer = new Writer(config);
        """
        run = subprocess.run(
            [_NODE, "--input-type=module", "-e", prelude + code],
            input=json.dumps({"config": config, "data": payload}),
            cwd=_ROOT,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_cross_language_prefix_and_correction(self):
        evidence = 'परीक्षण ✅ "café" 🧑‍💻 \\ / e\u0301'
        initial, delta, full, empty = self.run_node(
            """
            const id = writer.assert('tests.pass', data.evidence);
            writer.assert('build.ready', '🟢'.repeat(512));
            const initial = writer.packet();
            writer.retract(id, 'Rerun invalidated first result');
            writer.assert('!tests.pass', 'Rerun failed');
            console.log(JSON.stringify([
                initial, writer.packet(data.base), writer.packet(), writer.packet(writer.cursor())
            ]));
            """,
            evidence=evidence,
            base=cursor(_POLICY, self._prefix(evidence)),
        )
        local = ()
        for envelope in (initial, delta, full, empty):
            local = load_packet(_POLICY, local, json.dumps(envelope), writers={"ci"})
            self.assertEqual(envelope, packet(_POLICY, local, envelope["base"]))
            self.assertEqual(envelope["digest"], digest(_POLICY, local))
        self.assertEqual([len(p["events"]) for p in (initial, delta, full, empty)], [2, 2, 4, 0])
        self.assertEqual(local[0].evidence, evidence)
        self.assertEqual(evaluate(_POLICY, local, "tests.pass")["status"], "refuted")

    @staticmethod
    def _prefix(evidence):
        _, events = parse(
            "wire 1 interop\nsource ci tests.pass build.ready\nsource qa tests.pass\n"
            f"ci:1 + tests.pass {json.dumps(evidence)}\n"
            f"ci:2 + build.ready {json.dumps('🟢' * 512)}\n"
        )
        return events

    def test_rejected_inputs_leave_sequence_intact(self):
        full = self.run_node(
            r"""
            assert.throws(() => new Writer({...config, agent: 'unknown'}));
            assert.throws(() => new Writer({...config, policy: 'unbound'}));
            assert.throws(() => new Writer({...config, sources: {ci: ['!x']}}));
            config.sources.ci.push('rogue');
            assert.throws(() => writer.assert('rogue', 'test'));
            assert.throws(() => writer.assert('!!tests.pass', 'test'));
            for (const text of ['', ' ', 'a\nb', '\ud800', 'a\u202eb', 'x'.repeat(513)]) {
                assert.throws(() => writer.assert('tests.pass', text));
            }
            const id = writer.assert('tests.pass', 'Pass');
            assert.equal(id, 'ci:1');
            assert.throws(() => writer.retract('qa:1', 'other source'));
            assert.throws(() => writer.retract(id, ''));
            assert.throws(() => writer.packet({ci: [1, 'wrong tip']}));
            assert.throws(() => writer.packet({qa: writer.cursor().ci}));
            assert.throws(() => { writer.packet().events[0].seq = 5; });
            writer.retract(id, 'Correction');
            assert.throws(() => writer.retract(id, 'Already withdrawn'));
            console.log(JSON.stringify(writer.packet()));
            """
        )
        local = load_packet(_POLICY, (), full, writers={"ci"})
        self.assertEqual(len(local), 2)
        self.assertEqual(evaluate(_POLICY, local, "tests.pass")["status"], "unknown")
