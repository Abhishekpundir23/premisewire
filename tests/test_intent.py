"""Check independent judgments, the proposal wire and the existing confirmation boundary."""

import io
import json
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.cli import _parser
from premisewire.intent import propose_scope, select_scope
from premisewire.scope import scope_request

_ROOT = Path(__file__).resolve().parents[1]
_BEFORE = _ROOT / "examples/rerun/before.json"
_AFTER = _ROOT / "examples/rerun/after.json"
_PIN = json.loads(_BEFORE.read_bytes())["fingerprint"]
_HEAD = json.loads(_AFTER.read_bytes())["fingerprint"]
_SUBJECT = ["--case", "parcel", "--baseline", _PIN]
_FLAGS = ["--status", "yes", "--receipt", "no", "--clarify", "no"]
_KEYS = ("status", "receipt", "clarify")


def _combinations():
    for answers in product(("yes", "no", "unsure"), repeat=3):
        yield dict(zip(_KEYS, answers, strict=True))


def _malformed():
    yield from (None, [], 1, True, "yes", ["yes", "no", "no"], {})
    # Even if ambiguity is already established, every other field must be well formed.
    base = dict(clarify="yes", receipt="unsure", status="yes")
    yield base | {"grant": "both"}
    yield base | {"confirmed": "both"}
    for key in base:
        yield {k: v for k, v in base.items() if k != key}
        for value in (None, True, 1, {}, ["yes"], "", "no ", "YES", "unknown"):
            yield base | {key: value}


class IntentProposal(unittest.TestCase):
    def test_all_27_selections_are_ordinary_scope_requests(self):
        actions = {
            ("yes", "yes", "no"): "both",
            ("yes", "no", "no"): "status",
            ("no", "yes", "no"): "receipt",
        }
        for judgments in _combinations():
            with self.subTest(judgments=judgments):
                expected = actions.get(tuple(judgments.values()), "clarify")
                self.assertEqual(select_scope(judgments), expected)
                self.assertEqual(
                    propose_scope("parcel", _PIN, judgments),
                    scope_request("parcel", _PIN, expected),
                )

    def test_reject_malformed_judgments_and_authority(self):
        for bad in _malformed():
            with self.subTest(bad=bad), self.assertRaises(WireError):
                propose_scope("parcel", _PIN, bad)

    def test_clarification_still_checks_case_and_baseline(self):
        unclear = dict(status="yes", receipt="unsure", clarify="no")
        for case, pin in [("Other case", _PIN), ("parcel", "bad")]:
            with self.subTest(case=case, pin=pin), self.assertRaises(WireError):
                propose_scope(case, pin, unclear)

    def test_cli_requires_exactly_one_of_each_flag_and_no_authority(self):
        parser = _parser()
        args = [*_SUBJECT, *_FLAGS]
        invalid = [
            [*args, "--grant", "both"],
            [*args, "--confirmed", "status"],
            [*_SUBJECT, "--sta", "yes", *_FLAGS[2:]],
            [*_SUBJECT, "--status", "true", *_FLAGS[2:]],
        ]
        for i in range(0, len(args), 2):
            invalid.append(args[:i] + args[i + 2 :])
            invalid.append([*args, args[i] + "=" + args[i + 1]])
        for flags in invalid:
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    parser.parse_args(["scope", "propose", *flags])
                self.assertEqual(error.exception.code, 2)

    def test_cli_emits_only_canonical_proposals(self):
        for status, receipt, clarify, expected in (
            ("no", "yes", "no", "receipt"),
            ("yes", "yes", "no", "both"),
            ("yes", "unsure", "no", "clarify"),
            ("yes", "yes", "yes", "clarify"),
        ):
            with self.subTest(status=status, receipt=receipt, clarify=clarify):
                flags = ["--status", status, "--receipt", receipt, "--clarify", clarify]
                run = subprocess.run(
                    [sys.executable, "-m", "premisewire", "scope", "propose", *_SUBJECT, *flags],
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                wire = canonical(scope_request("parcel", _PIN, expected))
                self.assertEqual(run.stdout, (wire + "\n").encode())

    def test_cli_proposal_piped_to_confirm_obeys_grant_and_independent_choice(self):
        command = [sys.executable, "-m", "premisewire", "scope"]
        for choice, grant, code, outcome in (
            ("status", "both", 0, "answered"),
            ("status", "receipt", 1, "denied"),
            ("both", "both", 2, None),
        ):
            with (
                self.subTest(choice=choice, grant=grant),
                subprocess.Popen(
                    [*command, "propose", *_SUBJECT, *_FLAGS],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                ) as producer,
            ):
                result = subprocess.run(
                    [
                        *command,
                        "confirm",
                        choice,
                        "-",
                        _BEFORE,
                        _AFTER,
                        *_SUBJECT,
                        "--grant",
                        grant,
                        "--latest",
                        _HEAD,
                    ],
                    stdin=producer.stdout,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(producer.wait(timeout=10), 0, producer.stderr.read())
                self.assertEqual(result.returncode, code, result.stderr)
                if outcome is None:
                    self.assertFalse(result.stdout)
                    self.assertIn(b"confirmed operation", result.stderr)
                else:
                    record = json.loads(result.stdout)
                    self.assertEqual(record["outcome"], outcome)
                    self.assertEqual(record["answer"], {"status": "unknown"} if not code else None)


@unittest.skipUnless(shutil.which("node"), "Node.js not available")
class IntentNode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        version = subprocess.check_output([cls.node, "--version"], text=True, timeout=10)
        if int(version.lstrip("v").split(".")[0]) < 22:
            raise unittest.SkipTest("Node.js 22+ required")

    def test_native_suite(self):
        run = subprocess.run(
            [self.node, "--test", "integrations/node/intent.test.mjs"],
            cwd=_ROOT,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_node_and_python_agree_on_wires_and_invalid_inputs(self):
        script = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { proposeScope } from './integrations/node/intent.mjs';
const {pin, valid, invalid} = JSON.parse(readFileSync(0,'utf8'));
for (const row of invalid) assert.throws(()=>proposeScope('parcel',pin,row));
console.log(JSON.stringify(valid.map(row=>encodeChallenge(proposeScope('parcel',pin,row)))));
"""
        valid = list(_combinations())
        result = subprocess.run(
            [self.node, "--input-type=module", "-e", script],
            input=canonical(dict(pin=_PIN, valid=valid, invalid=list(_malformed()))),
            encoding="utf-8",
            cwd=_ROOT,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [canonical(propose_scope("parcel", _PIN, row)) for row in valid],
        )
