"""Only the trusted host can grant access or bind a result to a current observation."""

import json
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import _hash
from premisewire.scope import resolve_scope, scope_request


class ScopeTest(unittest.TestCase):
    def setUp(self):
        case = demo_plan()["cases"][3]
        self.a, self.b = case["before"], case["after"]
        self.pin = self.a["fingerprint"]
        self.head = self.b["fingerprint"]
        self.log = []

        def load():
            self.log.append("load")
            return self.a, self.b

        def latest():
            self.log.append("latest")
            return self.head

        self.opts = dict(case_id="paper", baseline=self.pin, grant="both", load=load, latest=latest)
        self.q = scope_request("paper", self.pin, "both")

    def test_all_grants_never_narrow_or_leak(self):
        fields = {"status": {"status": "supported"}, "receipt": {"receipt_current": False}}
        fields["both"] = fields["status"] | fields["receipt"]
        for selection, grant in product((*fields, "clarify"), (*fields, "none")):
            self.log.clear()
            q = scope_request("paper", self.pin, selection)
            result = resolve_scope(canonical(q).encode() + b"\n", **(self.opts | dict(grant=grant)))
            state = (
                "clarify"
                if selection == "clarify"
                else ("answered" if grant in (selection, "both") else "denied")
            )
            expected = fields[selection] if state == "answered" else None
            self.assertEqual(
                result,
                dict(
                    format="premisewire/scope-result/1",
                    case="paper",
                    request=_hash(q),
                    outcome=state,
                    answer=expected,
                ),
            )
            self.assertEqual(self.log, ["load", "latest"] if expected else [])

    def test_last_read_and_post_load_mutation(self):
        for observed, state in ((None, "unavailable"), (self.pin, "superseded")):
            result = resolve_scope(self.q, **(self.opts | dict(latest=lambda v=observed: v)))
            self.assertEqual(result["outcome"], state)
            self.assertIsNone(result["answer"])

        def update():
            self.b["status"] = "refuted"
            self.b["fingerprint"] = self.pin
            self.q["select"] = "receipt"
            return self.head

        result = resolve_scope(self.q, **(self.opts | dict(latest=update)))
        self.assertEqual(result["answer"], {"status": "supported", "receipt_current": False})
        self.assertEqual(result["request"], _hash(scope_request("paper", self.pin, "both")))

    def test_invalid_request_rejected_before_lookup(self):
        wire = canonical(self.q)
        for msg in (
            wire + " ",
            wire + "\n\n",
            b"\xef\xbb\xbf" + wire.encode(),
            b"\xff",
            b" " * 1025,
            "[]",
            '{"case":"paper",' + wire[1:],
            self.q | dict(select="*"),
            self.q | dict(grant="both"),
            self.q | dict(case="other"),
            self.q | dict(baseline=self.head),
            self.q | dict(select=True),
            self.q | dict(select=[]),
            self.q | dict(format="premisewire/scope/2"),
        ):
            with self.subTest(msg=repr(msg)[:16]), self.assertRaises(WireError):
                resolve_scope(msg, **self.opts)
        self.assertFalse(self.log)

    def test_invalid_grant_or_readers(self):
        async def asynchronous():
            return None

        def generator():
            yield None

        for inputs in (
            dict(grant="all"),
            dict(grant=None),
            dict(grant=True),
            dict(grant=["status"]),
            dict(load=None),
            dict(load=asynchronous),
            dict(latest=generator),
            dict(case_id="Not_valid"),
            dict(baseline="f" * 65),
        ):
            with self.assertRaises(WireError):
                resolve_scope(self.q, **(self.opts | inputs))
        self.assertFalse(self.log)

    def test_invalid_or_unrelated_evidence_cannot_be_projected(self):
        for pair in (
            [],
            [self.a],
            (self.b, self.a),
            (self.a, self.b | dict(status="refuted")),
            (self.a, demo_plan()["cases"][0]["after"]),
        ):
            with self.assertRaises(WireError):
                resolve_scope(self.q, **(self.opts | dict(load=lambda v=pair: v)))
        self.assertFalse(self.log)
        with self.assertRaises(WireError):
            resolve_scope(self.q, **(self.opts | dict(latest=lambda: "not-a-fingerprint")))
        self.assertEqual(self.log, ["load"])

    def cli(self, *args, expected=0, data=b""):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "scope", *args],
            input=data,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(p.returncode, expected, p.stderr)
        if expected == 2:
            self.assertFalse(p.stdout)
            self.assertNotIn(b"Traceback", p.stderr)
            return
        self.assertFalse(p.stderr)
        return p.stdout

    def test_cli_works_across_stdin_and_reads_only_authorized_paths(self):
        common = ["--case", "paper", "--baseline", self.pin]
        request = self.cli("request", "both", *common)
        self.assertEqual(json.loads(request), self.q)
        with tempfile.TemporaryDirectory() as d:
            a, b, head = [Path(d) / name for name in ["before", "after", "latest"]]
            cmd = ["resolve", "-", a, b, *common, "--observe", head]
            result = self.cli(*cmd, "--grant", "receipt", data=request, expected=1)
            self.assertEqual(json.loads(result)["outcome"], "denied")
            self.cli(*cmd, data=request, expected=2)
            self.cli(*cmd, "--grant", "receipt", "--grant", "both", data=request, expected=2)
            a.write_text(canonical(self.a))
            b.write_text(canonical(self.b))
            head.write_bytes((self.head + "\n").encode())
            out = self.cli(*cmd, "--grant", "both", data=request)
            self.assertEqual(json.loads(out), resolve_scope(self.q, **self.opts))
            for pin, want in ((self.pin, "superseded"), ("unavailable", "unavailable")):
                head.write_text(pin)
                result = self.cli(*cmd, "--grant", "both", data=request, expected=1)
                self.assertEqual(json.loads(result)["outcome"], want)
            head.write_text("!")
            self.cli(*cmd, "--grant", "both", data=request, expected=2)
