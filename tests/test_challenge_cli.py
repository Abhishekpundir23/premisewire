"""Exercise the actual offline sender and receiver entry points."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from experiments.trial import _inputs, _setup
from premisewire.challenge_binary import unpack_challenge


class ChallengeCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.old = "examples/rerun/before.json"
        self.new = "examples/rerun/after.json"
        self.head = json.loads(Path(self.new).read_bytes())["fingerprint"]

    def save(self, key, raw):
        path = self.folder / key
        path.write_bytes(raw)
        return str(path)

    def cli(self, *args, data=b"", code=0):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "challenge", *args],
            input=data,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, code, p.stderr)
        if code == 2:
            self.assertFalse(p.stdout)
            self.assertNotIn(b"Traceback", p.stderr)
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def test_sender_receiver_binary_and_json_transports(self):
        scope = ["--case", "parcel", "--receipt", "current"]
        seal = (
            self.cli("seal", self.old, self.new, "--case", "parcel", "--field", "receipt_current")
            .decode()
            .strip()
        )
        messages = []
        for binary in ([], ["--binary"]):
            q = self.cli("plan", self.old, self.new, *scope, *binary)
            w = self.cli("answer", self.old, self.new, "-", *binary, data=q)
            raw = unpack_challenge if binary else json.loads
            messages.append((raw(q), raw(w)))
            self.assertEqual(raw(q)["ask"], [])
            self.assertEqual(raw(w)["rows"], [])
            verification = ["verify", self.old, self.save("req", q), "-", *scope, "--expect", seal]
            result = json.loads(self.cli(*verification, "--latest", self.head, data=w, code=1))
            self.assertEqual(result["answer"], {"receipt_current": False})
            self.assertEqual(result["outcome"], "correct")
            for latest, expected in (
                (["--unavailable"], "unavailable"),
                (["--latest", "0" * 64], "superseded"),
            ):
                blocked = json.loads(self.cli(*verification, *latest, code=1, data=w))
                self.assertEqual(blocked["outcome"], expected)
                self.assertIsNone(blocked["answer"])
        self.assertEqual(messages[0], messages[1])

    def test_valid_agreement_in_mixed_encoding_and_invalid_inputs(self):
        opts = ["--case", "parcel", "--status", "unknown", "--receipt", "stale"]
        q = self.cli("plan", self.old, self.new, *opts, "--binary")
        path = self.save("q", q)
        w = self.cli("answer", self.old, self.new, path)
        pin = self.cli("seal", self.old, self.new, "--case", "parcel").decode().strip()
        check = ["verify", self.old, path, "-", *opts, "--expect", pin]
        self.assertEqual(
            json.loads(self.cli(*check, "--latest", self.head, data=w))["outcome"], "agree"
        )
        self.cli(*check, data=w, code=2)
        self.cli(*check, "--latest", self.head, "--unavailable", data=w, code=2)
        self.cli(*check, "--latest", self.head, data=w + b"\n", code=2)
        self.cli("answer", self.old, self.new, "-", data=b"x" * 16385, code=2)
        self.cli("plan", self.old, self.new, "--case", "parcel", code=2)
        self.cli("plan", self.old, self.new, *opts, "--status", "supported", code=2)
        self.cli("plan", "-", "-", *opts, data=Path(self.old).read_bytes(), code=2)

    def test_challenge_only_a_disputed_trial_field(self):
        frozen, design, tasks, template, proposals = _setup()
        forms = _inputs(tasks, template, proposals, "attrition")["responses"]

        def store(name, value):
            return self.save(name, json.dumps(value).encode())

        args = [
            "from-trial",
            store("pilot", frozen),
            store("design", design),
            "--expect",
            design["digest"],
            "--responses",
            store("a", forms[0]),
            "--responses",
            store("b", forms[1]),
            "--side",
            "manual",
        ]
        q = unpack_challenge(self.cli(*args, "--case", "run-09-1", "--binary"))
        self.assertEqual(q["claim"], {"receipt_current": True})
        self.cli(*args, "--case", "run-01-1", code=2)
