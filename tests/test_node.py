"""Cross-runtime wire vectors. Launch a real JavaScript producer without npm."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from premisewire import (
    WireError,
    cursor,
    digest,
    evaluate,
    load_packet,
    pack,
    packet,
    parse,
    policy_id,
)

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
    def run_node(self, code, *, policy=_POLICY, **payload):
        config = {"policy": policy_id(policy), "agent": "ci", "sources": policy.sources}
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

    def test_binary_frames_match_python_byte_for_byte(self):
        source = (
            "wire 1 binary\nsource ci tests.pass build.ready\n"
            "source qa tests.pass\nsource build build.ready\n"
        )
        evidence = 'café ✓ परीक्षण "phase 1" 🧑‍💻'
        policy, events = parse(
            source
            + f"ci:1 + tests.pass {json.dumps(evidence)}\n"
            + f"ci:2 + build.ready {json.dumps('🟢' * 512)}\n"
            + 'ci:3 - ci:1 "Wrong revision"\n'
            + 'ci:4 + !tests.pass "Retry failed"\n'
        )
        checkpoint = cursor(policy, events[:2])
        frames = self.run_node(
            """
            const empty = writer.binary();
            config.sources.aa = ['renumber'];
            config.sources.ci.unshift('added');
            delete config.sources.qa;
            assert.throws(() => writer.assert('added', 'Undeclared'));
            const id = writer.assert('tests.pass', data.evidence);
            writer.assert('build.ready', '🟢'.repeat(512));
            const initial = writer.binary();
            writer.retract(id, 'Wrong revision');
            writer.assert('!tests.pass', 'Retry failed');
            assert.throws(() => writer.binary({ci: [2, 'wrong tip']}));
            const frames = [
                empty, initial, writer.binary(data.checkpoint),
                writer.binary(), writer.binary(writer.cursor())
            ];
            assert.ok(frames.every(frame => Buffer.isBuffer(frame)));
            console.log(JSON.stringify(frames.map(frame => frame.toString('hex'))));
            """,
            policy=policy,
            checkpoint=checkpoint,
            evidence=evidence,
        )
        empty, initial, delta, full, no_changes = map(bytes.fromhex, frames)
        self.assertEqual(empty, pack(policy, ()))
        self.assertEqual(initial, pack(policy, events[:2]))
        self.assertEqual(delta, pack(policy, events, checkpoint))
        self.assertEqual(full, pack(policy, events))
        self.assertEqual(no_changes, pack(policy, events, cursor(policy, events)))
        self.assertEqual(full[69], 1)  # build, ci, qa in sorted order
        self.assertLess(len(delta), len(full))
        local = ()
        for frame in (empty, initial, delta, no_changes, full):
            local = load_packet(policy, local, frame, writers={"ci"})
        self.assertEqual(local, events)
        with self.assertRaises(WireError):
            load_packet(policy, (), delta, writers={"ci"})
        with self.assertRaises(WireError):
            load_packet(policy, (), full, writers={"qa"})

    def test_binary_index_and_sequence_boundaries(self):
        atoms = " ".join(f"x{n:03d}" for n in reversed(range(128)))
        declarations = "".join(f"source a{n} x000\n" for n in range(31))
        policy, events = parse(
            f"wire 1 boundaries\nsource ci {atoms}\n{declarations}"
            + "".join(f'ci:{i} + !x127 "Observation"\n' for i in range(1, 257))
            + 'ci:257 - ci:256 "Correction"\n'
        )
        full, delta = self.run_node(
            """
            for (let n = 0; n < 256; n++) writer.assert('!x127', 'Observation');
            const checkpoint = writer.cursor();
            writer.retract('ci:256', 'Correction');
            console.log(JSON.stringify([
                writer.binary().toString('hex'), writer.binary(checkpoint).toString('hex')
            ]));
            """,
            policy=policy,
        )
        self.assertEqual(bytes.fromhex(full), pack(policy, events))
        self.assertEqual(bytes.fromhex(delta), pack(policy, events, cursor(policy, events[:-1])))
