"""Check change reports against the independent Node.js reader."""

import json
import shutil
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path

from experiments.changes.scenarios import cases, stress_case
from premisewire import canonical, cursor, digest, packet, parse, trace_changes, verify_changes

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_REPLAY = r"""
import { readFileSync } from 'node:fs';
import { traceChanges, verifyChanges } from './integrations/node/changes.mjs';
const rows = JSON.parse(readFileSync(0, 'utf8'));
const answers = rows.map(([host, wire]) => wire === null ?
  traceChanges(host) : verifyChanges(Buffer.from(wire), host).orders);
console.log(JSON.stringify(answers));
"""


def _host(policy, before, after, goal, order):
    return dict(
        policy=asdict(policy),
        events=packet(policy, after)["events"],
        opening=cursor(policy, before),
        before_snapshot=digest(policy, before),
        after_snapshot=digest(policy, after),
        goal=goal,
        order=order,
    )


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for change replay")
class ChangesNode(unittest.TestCase):
    def node(self, rows):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _REPLAY],
            cwd=_ROOT,
            input=canonical(rows),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_every_transfer_prefix_and_four_writer_case_in_both_modes(self):
        rows, expected = [], []
        for _, policy, events, goal, _ in [*cases(), stress_case()]:
            for start in range(len(events) + 1):
                base = events[:start]
                for order in (None, [e.id for e in events[start:]]):
                    host = _host(policy, base, events, goal, order)
                    report = trace_changes((policy, base), (policy, events), goal, order=order)
                    rows.append((host, canonical(report) + "\n"))
                    expected.append(report["orders"])
        self.assertEqual(len(rows), 568)
        self.assertEqual(self.node(rows), expected)

    def test_python_accepts_node_witnesses_above_safe_integer_range(self):
        policy, events = parse(
            "wire 1 large\nsource a z x\nsource a- x\nsource b q\n"
            "rule stop !ready <- !q\nrule go ready <- x & q\n"
            + "".join(
                f'{agent}:{i} + {literal} "Report 📁"\n'
                for agent, literal in (("a-", "!x"), ("a", "x"), ("b", "q"))
                for i in range(1, 16)
            )
        )
        host = _host(policy, (), events, "ready", None)
        (report,) = self.node([(host, None)])
        checked = verify_changes((policy, ()), (policy, events), "ready", report)
        self.assertGreater(int(checked["orders"]), 2**53)
        self.assertEqual(checked["findings"]["returned"]["yes"][0], "a:1")
