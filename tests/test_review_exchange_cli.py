import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.exchange_pipe import _CLI, _peer, _run, run
from premisewire.protocol import decode


@unittest.skipUnless(os.name == "posix", "local CLI pipes")
class ExchangeCLI(unittest.TestCase):
    def test_real_process_round_trip_recovery_and_withdrawal(self):
        for encoding, size in (("json", 111), ("a2a", 243)):
            with self.subTest(encoding=encoding):
                result = run(encoding)
                self.assertEqual(result["offer_bytes"], size)
                self.assertTrue(result["receipt_recovered"])
                self.assertTrue(result["interrupted_read_withheld"])
                self.assertTrue(result["historical_receipt_preserved"])
                brief, audit = result["before_correction"]
                self.assertEqual(
                    brief,
                    dict(
                        id="brief", field="status", revision=3, after="supported", now="unverified"
                    ),
                )
                self.assertEqual(
                    audit,
                    dict(
                        id="audit",
                        field="receipt_current",
                        revision=2,
                        after=False,
                        now="unverified",
                    ),
                )

    def test_failed_live_confirmation_exposes_only_the_probe(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        _, _, _, left = _peer(root / "a")
        _, _, route, right = _peer(root / "b")
        path = root / "offer"
        path.write_bytes(_run("offer", *left))

        def reject(*args, data=b""):
            proc = subprocess.run([*_CLI, *args], input=data, capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stdout

        args = ["accept", *right, "--offer", path]
        for reply in (b"", b'{"id":"bad"}\n', b" " * 4097 + b"\n"):
            probe = decode(reject(*args, data=reply))
            self.assertEqual(set(probe), {"nonce", "format", "id"})
            self.assertEqual(probe["id"], json.loads(path.read_bytes())["id"])
            self.assertEqual(probe["format"], "premisewire/review-probe/1")
        self.assertEqual(reject("receipt", *route), b"")
        for extra in (
            ["--task", "other"],
            ["--encoding", "a2a"],
            ["--send", "desk"],
            ["--offer", path],
        ):
            self.assertEqual(reject(*args, *extra), b"")
        self.assertEqual(reject("accept", *right, "--offer", "-"), b"")
        self.assertEqual(reject("read", *right), b"")
        self.assertEqual(
            reject("verify", "--offer", path, "--receipt", "-", data=path.read_bytes()), b""
        )
        self.assertEqual(reject("withdraw", *route, "--notice", "-", data=path.read_bytes()), b"")
