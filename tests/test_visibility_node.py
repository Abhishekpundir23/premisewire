"""Replay atomic decisions independently in Python and Node.js."""

import json
import shutil
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path

from experiments.changes.oracle import windows
from experiments.changes.scenarios import cases, stress_case
from premisewire import (
    WireError,
    canonical,
    cursor,
    digest,
    packet,
    parse,
    trace_visibility,
    verify_visibility,
)

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_PEER = """
import { readFileSync } from 'node:fs';
import { traceVisibility, verifyVisibility } from './integrations/node/visibility.mjs';
const rows = JSON.parse(readFileSync(0, 'utf8'));
const answers = rows.map(([host, wire]) => wire === null ?
  traceVisibility(host) : verifyVisibility(Buffer.from(wire), host).complete);
console.log(JSON.stringify(answers));
"""


def _host(policy, base, events, goal, boundaries):
    return dict(
        policy=asdict(policy),
        events=packet(policy, events)["events"],
        opening=cursor(policy, base),
        before_snapshot=digest(policy, base),
        after_snapshot=digest(policy, events),
        goal=goal,
        boundaries=boundaries,
    )


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for visibility replay")
class VisibilityNode(unittest.TestCase):
    def node(self, rows):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _PEER],
            cwd=_ROOT,
            input=canonical(rows),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_all_transfer_openings_with_commits_and_missing_boundaries(self):
        rows, expected = [], []
        for _, policy, events, goal, _ in cases():
            for base, paths in windows(events):
                ids = [e.id for e in paths[-1]]
                pairs = [ids[i : i + 2] for i in range(0, len(ids), 2)]
                for gaps in (False, True):
                    boundaries = [
                        dict(kind="gap" if gaps and i == 0 else "commit", events=chunk)
                        for i, chunk in enumerate(pairs)
                    ]
                    report = trace_visibility(
                        (policy, base), (policy, events), goal, boundaries=boundaries
                    )
                    rows.append(
                        (_host(policy, base, events, goal, boundaries), canonical(report) + "\n")
                    )
                    expected.append(not gaps)
        self.assertEqual(len(rows), 1026)
        self.assertEqual(self.node(rows), expected)

    def test_python_verifies_node_reports_including_empty_and_omitted_interiors(self):
        _, policy, events, goal, _ = stress_case()
        large, updates = parse(
            "wire 1 large\n"
            + "".join(f"source writer{i} p\n" for i in range(13))
            + "".join(f'writer{i}:1 + p "Source 📁"\n' for i in range(13))
        )
        mixed, suffix = parse(
            "wire 1 stock\nsource desk p q\n"
            'desk:1 + p "Original"\ndesk:2 + p "Replacement"\n'
            'desk:3 - desk:1 "Correction"\ndesk:4 + q "Other question"'
        )
        inputs = [
            (policy, events, events, goal, []),
            (policy, (), events, goal, [dict(kind="commit", events=[e.id for e in events])]),
            (large, (), updates, "p", [dict(kind="commit", events=[e.id for e in updates])]),
            (
                mixed,
                suffix[:1],
                suffix,
                "p",
                [
                    dict(kind="commit", events=["desk:2", "desk:3"]),
                    dict(kind="gap", events=["desk:4"]),
                ],
            ),
        ]
        outputs = self.node([(_host(*args), None) for args in inputs])
        for args, report in zip(inputs, outputs, strict=True):
            policy, base, events, goal, boundaries = args
            checked = verify_visibility(
                (policy, base), (policy, events), goal, report, boundaries=boundaries
            )
            self.assertEqual(checked, report)
            if boundaries:
                changed = [dict(row, kind="gap") for row in boundaries]
                with self.assertRaises(WireError):
                    verify_visibility(
                        (policy, base), (policy, events), goal, report, boundaries=changed
                    )
        self.assertEqual(outputs[0]["steps"], [])
        self.assertIn("conflict", outputs[1]["steps"][0]["interior"])
        self.assertIsNone(outputs[2]["steps"][0]["interior"])
        self.assertEqual(outputs[3]["findings"]["evidence_only"], "yes")
