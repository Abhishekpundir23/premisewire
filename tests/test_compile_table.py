"""Check local table compilation and independent comparison without an OPA install."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.tables import artifacts, binding, fixture
from integrations.opa.compile_table import main
from premisewire import WireError


class CompilerCommand(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.pair = binding("v1")
        store = artifacts(fixture)
        self.table = store[self.pair["artifact"]]
        self.source = self.path / "policy.rego"
        self.source.write_bytes(store[self.pair["rego"]])
        self.target = self.path / "proposal.pwt"
        self.target.write_bytes(self.table)
        self.args = ["opa", "--rego", str(self.source), "--rego-pin", self.pair["rego"]]

    def invoke(self, *args, evaluate=fixture):
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf8")
        errors = io.StringIO()
        with (
            patch("integrations.opa.compile_table.LocalOPA", return_value=evaluate),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            code = main([*self.args, *args])
            output.flush()
            return code, output.buffer.getvalue(), errors.getvalue()

    def check(self, pin, **kwargs):
        return self.invoke("--check", str(self.target), "--table-pin", pin, **kwargs)

    def test_writes_only_canonical_bytes_or_the_checked_binding(self):
        self.assertEqual(self.invoke(), (0, self.table, ""))
        code, out, err = self.check(self.pair["artifact"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), dict(action="matched", table=self.pair))

    def test_comparison_detects_a_validly_encoded_but_inaccurate_row(self):
        wrong = self.table.replace(b"YYY RSSR", b"YYY SSSR")
        self.target.write_bytes(wrong)
        code, out, err = self.check(sha256(wrong).hexdigest())
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(json.loads(out), {"action": "differ"})

    def test_wrong_pins_abort_before_evaluation(self):
        code, out, _ = self.check("f" * 64, evaluate=self.fail)
        self.assertEqual((code, out), (2, b""))
        self.source.write_bytes(b"modified")
        self.assertEqual(self.invoke(evaluate=self.fail)[:2], (2, b""))

    def test_no_partial_artifact_or_adapter_diagnostics_on_error(self):
        calls = 0

        def error(raw, facts):
            nonlocal calls
            calls += 1
            if calls == 54:
                raise WireError("sensitive details")
            return fixture(raw, facts)

        self.assertEqual(self.invoke(evaluate=error), (2, b"", "release table validation failed\n"))
        self.assertEqual(calls, 54)

    def test_duplicate_or_half_supplied_pins_are_usage_errors(self):
        for extra in (
            ["--check", str(self.target)],
            ["--table-pin", "e" * 64],
            ["--rego-pin", "e" * 64],
        ):
            with self.assertRaises(SystemExit) as system_exit:
                self.invoke(*extra)
            self.assertEqual(system_exit.exception.code, 2)
