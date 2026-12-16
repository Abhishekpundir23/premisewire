"""Confirm byte-for-byte question, reply and host parity with the Node.js adapter."""

import json
import shutil
import subprocess
import unittest
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply

_ROOT = Path(__file__).resolve().parents[1]
_A, _B = [
    json.loads((_ROOT / "examples/rerun" / name).read_bytes())
    for name in ("before.json", "after.json")
]
_DEFAULTS = dict(
    case_id="parcel",
    baseline=_A["fingerprint"],
    observed=_B["fingerprint"],
    turn="round-2",
    anchor="status",
    mode="focused",
)
_JS = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { openClarification, clarificationReply } from './integrations/node/clarify.mjs';

const {a, b, rows} = JSON.parse(readFileSync(0, 'utf8'));
for (const row of rows) {
  const {case_id:caseId,...options} = row.config;
  const turn = openClarification({caseId,...options});
  assert.equal(encodeChallenge(turn.question), row.question);
  const calls = [];
  const host = {
    ...row.host, load() { calls.push('load'); return [a,b]; },
    latest() { calls.push('latest'); return row.head; },
  };
  if (row.invalid) {
    assert.throws(()=>turn.finish(Buffer.from(row.invalid,'hex'),host));
  } else {
    if (row.choice) {
      const q = Buffer.from(row.question + '\n');
      assert.equal(encodeChallenge(clarificationReply(q,row.choice)),row.reply);
    }
    const wire = row.reply ? Buffer.from(row.reply + '\n') : null;
    assert.equal(encodeChallenge(turn.finish(wire,host)),row.result);
  }
  assert.throws(()=>turn.finish(null,host),/closed/);
  assert.deepEqual(calls,row.calls);
}
"""


@unittest.skipUnless(shutil.which("node"), "Node.js not available")
class ClarifyNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        version = subprocess.check_output([cls.node, "--version"], text=True, timeout=10)
        if int(version.lstrip("v").split(".")[0]) < 22:
            raise unittest.SkipTest("Node.js 22+ required")

    def test_native_suite(self):
        run = subprocess.run(
            [self.node, "--test", "integrations/node/clarify.test.mjs"],
            cwd=_ROOT,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def compare(self, rows):
        run = subprocess.run(
            [self.node, "--input-type=module", "-e", _JS],
            input=canonical(dict(a=_A, b=_B, rows=rows)),
            encoding="utf-8",
            cwd=_ROOT,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def row(
        self,
        choice="keep",
        *,
        state="active",
        grant="both",
        confirmed="status",
        head=_B["fingerprint"],
        invalid=None,
        **kwargs,
    ):
        config = _DEFAULTS | kwargs
        turn = Clarification(**config)
        question = canonical(turn.question)
        host = dict(state=state, grant=grant, confirmed=confirmed)
        calls = []

        def load():
            calls.append("load")
            return _A, _B

        def latest():
            calls.append("latest")
            return head

        record = dict(config=config, host=host, head=head, calls=calls, question=question)
        if invalid is not None:
            with self.assertRaises(WireError):
                turn.finish(invalid, **host, load=load, latest=latest)
            self.assertEqual(calls, [])
            return dict(record, invalid=invalid.hex())
        reply = canonical(clarification_reply(question, choice)) if choice else None
        wire = (reply + "\n").encode() if reply else None
        result = turn.finish(wire, **host, load=load, latest=latest)
        with self.assertRaises(WireError):
            turn.finish(wire, **host, load=load, latest=latest)
        return dict(record, choice=choice, reply=reply, result=canonical(result))

    def test_cross_runtime_modes_anchors_grants_and_confirmations(self):
        direct = ("status", "receipt", "both", "clarify")
        modes = {"direct": direct, "focused": ("keep", "add", "switch", "clarify")}
        rows = []
        for mode, choices in modes.items():
            for anchor, choice, grant, confirmed in product(
                ("status", "receipt"), choices, ("status", "receipt", "both", "none"), direct
            ):
                rows.append(
                    self.row(choice, mode=mode, anchor=anchor, grant=grant, confirmed=confirmed)
                )
        self.assertEqual(len(rows), 256)
        self.compare(rows)

    def test_stop_states_and_freshness_changes(self):
        rows = [
            self.row(None, state=state)
            for state in ("cancelled", "replaced", "skipped", "unsupported")
        ]
        rows.extend(
            [
                self.row(head=None),
                self.row(head=_A["fingerprint"]),
                self.row(observed=_A["fingerprint"]),
            ]
        )
        self.compare(rows)

    def test_replies_cannot_move_between_questions_or_change_encoding(self):
        def wire(**delta):
            q = Clarification(**(_DEFAULTS | delta)).question
            return canonical(clarification_reply(q, "clarify")).encode()

        good = wire()
        wires = [
            wire(turn="round-3"),
            wire(case_id="another"),
            wire(mode="direct"),
            wire(anchor="receipt"),
            wire(observed=_A["fingerprint"]),
            wire(baseline=_B["fingerprint"]),
            b"\xef\xbb\xbf" + good,
            b"\xff",
            good + b"\n\n",
            good + b"\r\n",
            good + b" ",
            b'{"choice":"clarify",' + good[1:],
            good.replace(b'"clarify"', b'"status"'),
            b"x" * 513,
        ]
        self.compare([self.row(invalid=data) for data in wires])
