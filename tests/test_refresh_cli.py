"""Check the operator path, including replacement of a head file between reads."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from premisewire import canonical, cli
from premisewire.challenge import answer_challenge, plan_challenge
from premisewire.challenge_binary import pack_challenge
from premisewire.pilot_demo import demo_plan
from premisewire.refresh import refresh_challenge, refresh_seal, unpack_refresh


class RefreshCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        first, second = demo_plan()["cases"][10:12]
        self.a, self.b, self.c = first["before"], first["after"], second["after"]
        self.key = first["id"]
        self.pin = self.c["fingerprint"]
        self.save("head", self.pin + "\n")
        for name, capture in zip("abc", (self.a, self.b, self.c), strict=True):
            self.save(name, canonical(capture))
        self.claim = {"status": "supported", "receipt_current": True}
        self.q = plan_challenge(self.a, self.b, case_id=self.key, claim=self.claim)
        self.w = answer_challenge(self.a, self.b, self.q)
        self.save("request", pack_challenge(self.q))
        self.save("reply", canonical(self.w))
        self.r = refresh_challenge(self.a, self.b, self.c, self.q)
        self.save("packet", canonical(self.r))
        self.renewal = refresh_seal(self.a, self.b, self.c, case_id=self.key)
        self.target = [
            "--case",
            self.key,
            "--status",
            "supported",
            "--receipt",
            "current",
            "--expect",
            self.q["seal"],
            "--renewal",
            self.renewal,
        ]
        self.check = ["recheck", "a", "request", "reply", "packet", *self.target]

    def save(self, name, value):
        (self.dir / name).write_bytes(value.encode() if isinstance(value, str) else value)

    def call(self, *args, code=0, data=b""):
        # Keep the caller's PYTHONPATH for source-only and installed-wheel runs.
        argv = [
            str(self.dir / arg)
            if arg in ("a", "b", "c", "request", "reply", "packet", "head")
            else arg
            for arg in args
        ]
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "challenge", *argv],
            input=data,
            capture_output=True,
            timeout=25,
        )
        self.assertEqual(p.returncode, code, p.stderr)
        if code == 2:
            self.assertFalse(p.stdout)
            self.assertNotIn(b"Traceback", p.stderr)
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def test_sender_and_receiver_have_separate_inputs_and_mixed_encodings(self):
        pin = self.call("renewal", "a", "b", "c", "--case", self.key)
        self.assertEqual(pin.decode(), self.renewal + "\n")
        field = self.call("renewal", "a", "b", "c", "--case", self.key, "--field", "status")
        self.assertNotEqual(field, pin)
        packet = self.call(
            "refresh", "a", "b", "c", "-", "--binary", data=canonical(self.q).encode()
        )
        self.assertEqual(unpack_refresh(packet), self.r)
        self.assertEqual(
            self.call("refresh", "a", "b", "c", "request").decode(), canonical(self.r) + "\n"
        )
        self.save("packet", packet)
        for path in ("b", "c"):
            (self.dir / path).unlink()
        live = self.call(*self.check, "--observe", "head", code=1)
        replay = self.call(*self.check, "--opened", self.pin, "--latest", self.pin, code=1)
        self.assertEqual(live, replay)
        result = json.loads(live)
        self.assertEqual(result["outcome"], "correct")
        self.assertEqual(result["changed_fields"], [])
        self.assertEqual(result["reused"], [0])
        self.assertEqual(result["exchange"]["reply"]["after"], self.pin)

    def test_agree_can_be_a_change_since_review(self):
        # At B the build failed, at C the proposed unknown verdict is accurate again.
        first, second = demo_plan()["cases"][:2]
        a, b, c = first["before"], first["after"], second["after"]
        key = first["id"]
        request = plan_challenge(a, b, case_id=key, claim={"status": "unknown"})
        self.save("a", canonical(a))
        self.save("request", canonical(request))
        self.save("reply", pack_challenge(answer_challenge(a, b, request)))
        self.save("packet", canonical(refresh_challenge(a, b, c, request)))
        self.save("head", c["fingerprint"])
        renewal = refresh_seal(a, b, c, case_id=key, fields=["status"])
        result = json.loads(
            self.call(
                "recheck",
                "a",
                "request",
                "reply",
                "packet",
                "--case",
                key,
                "--status",
                "unknown",
                "--expect",
                request["seal"],
                "--renewal",
                renewal,
                "--observe",
                "head",
            )
        )
        self.assertEqual(result["outcome"], "agree")
        self.assertEqual(result["changed_fields"], ["status"])
        self.assertEqual(result["differences"], [])

    def test_reopens_authority_after_validation_and_sees_replacement(self):
        import io
        from types import SimpleNamespace

        samples = []
        head = self.dir / "head"
        read_bytes = cli._read_bytes

        def read(path, limit):
            raw = read_bytes(path, limit)
            if path == str(head):
                samples.append(raw)
                self.save("next", self.b["fingerprint"])
                (self.dir / "next").replace(head)
            return raw

        args = [
            "challenge",
            "recheck",
            *[str(self.dir / k) for k in ("a", "request", "reply", "packet")],
            *self.target,
            "--observe",
            str(head),
        ]
        stdout = io.BytesIO()
        with (
            patch.object(cli, "_read_bytes", read),
            patch.object(sys, "stdout", SimpleNamespace(buffer=stdout)),
        ):
            code = cli.main(args)
        self.assertEqual(code, 1)
        self.assertEqual(samples, [(self.pin + "\n").encode(), self.b["fingerprint"].encode()])
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["outcome"], "superseded")
        self.assertIsNone(result["answer"])
        self.assertIsNone(result["exchange"])

    def test_offline_and_invalid_observations(self):
        self.save("head", "unavailable\n")
        out = self.call(*self.check, "--observe", "head", code=1)
        self.assertEqual(out, self.call(*self.check, "--unavailable", code=1))
        self.assertEqual(json.loads(out)["outcome"], "unavailable")
        for value in (self.pin + "\n\n", b"\xfe", ""):
            self.save("head", value)
            self.call(*self.check, "--observe", "head", code=2)
        for extra in (
            [],
            ["--observe", "-"],
            ["--latest", self.pin],
            ["--opened", self.pin, "--unavailable"],
            ["--unavailable", "--expect", self.q["seal"]],
            ["--latest", self.pin, "--observe", "head"],
        ):
            self.call(*self.check, *extra, code=2)

    def test_bad_packet_is_not_a_withheld_result(self):
        for bad in (
            b"PWR1",
            b" " * 16385,
            canonical(self.r | {"request": "f" * 64}),
            canonical(self.r) + " ",
        ):
            self.save("packet", bad)
            self.call(*self.check, "--unavailable", code=2)
        self.call("renewal", "a", "b", "b", "--case", self.key, code=2)
        self.call("refresh", "a", "-", "c", "-", code=2, data=canonical(self.b).encode())
