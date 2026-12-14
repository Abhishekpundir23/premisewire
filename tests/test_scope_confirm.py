"""A grant is an upper bound. A separately confirmed operation must match exactly."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.pilot_demo import demo_plan
from premisewire.scope import GRANTS, SELECTIONS, resolve_scope, scope_request
from premisewire.scope_confirm import resolve_confirmed_scope


class ConfirmedScope(unittest.TestCase):
    def setUp(self):
        case = demo_plan()["cases"][3]
        self.a, self.b = case["before"], case["after"]
        self.pin = self.a["fingerprint"]
        self.ctx = dict(
            case_id="review",
            baseline=self.pin,
            load=lambda: (self.a, self.b),
            latest=lambda: self.b["fingerprint"],
        )

    def test_require_same_choice_even_if_substitution_is_permitted(self):
        def blocked():
            self.fail("looked up evidence before matching confirmation")

        for select, confirmed, grant in product(SELECTIONS, SELECTIONS, GRANTS):
            wire = canonical(scope_request("review", self.pin, select)) + "\n"
            ctx = self.ctx | dict(grant=grant)
            if select == confirmed:
                self.assertEqual(
                    resolve_confirmed_scope(wire, confirmed=confirmed, **ctx),
                    resolve_scope(wire, **ctx),
                )
            else:
                with self.assertRaisesRegex(WireError, "confirmed operation"):
                    resolve_confirmed_scope(
                        wire, confirmed=confirmed, **(ctx | dict(load=blocked, latest=blocked))
                    )

    def test_freshness_and_permissions_survive_confirmation(self):
        request = scope_request("review", self.pin, "receipt")
        for grant, head, outcome in (
            ("none", self.pin, "denied"),
            ("status", self.pin, "denied"),
            ("receipt", None, "unavailable"),
            ("both", self.pin, "superseded"),
        ):
            r = resolve_confirmed_scope(
                request,
                confirmed="receipt",
                **(self.ctx | dict(grant=grant, latest=lambda head=head: head)),
            )
            self.assertEqual(r["outcome"], outcome)
            self.assertIsNone(r["answer"])
        for malformed in [
            request | {"confirmed": "receipt"},
            request | {"grant": "both"},
            request | {"case": "other"},
            request | {"baseline": self.b["fingerprint"]},
        ]:
            with self.assertRaises(WireError):
                resolve_confirmed_scope(malformed, confirmed="receipt", grant="both", **self.ctx)

    def test_cli_mismatch_fails_before_opening_files(self):
        wire = canonical(scope_request("review", self.pin, "status")).encode()
        with tempfile.TemporaryDirectory() as d:
            before, after = Path(d) / "a", Path(d) / "b"

            def check(choice):
                return subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "premisewire",
                        "scope",
                        "confirm",
                        choice,
                        "-",
                        before,
                        after,
                        "--case",
                        "review",
                        "--baseline",
                        self.pin,
                        "--grant",
                        "both",
                        "--latest",
                        self.b["fingerprint"],
                    ],
                    input=wire,
                    capture_output=True,
                    timeout=15,
                )

            bad = check("both")
            self.assertEqual(bad.returncode, 2)
            self.assertIn(b"confirmed operation", bad.stderr)
            self.assertFalse(bad.stdout)
            before.write_text(canonical(self.a))
            after.write_text(canonical(self.b))
            ok = check("status")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(json.loads(ok.stdout)["answer"], {"status": "supported"})

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_node_confirmation_cross_product(self):
        node = shutil.which("node")
        if int(subprocess.check_output([node, "--version"], text=True).split(".")[0][1:]) < 22:
            self.skipTest("Node.js 22+ required")
        script = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolveConfirmedScope } from './integrations/node/scope-confirm.mjs';
const {a,b,rows}=JSON.parse(readFileSync(0,'utf8'));
for(const {confirmed,wire,grant,result} of rows){
  let reads=0;
  const options={caseId:'review',baseline:a.fingerprint,confirmed,grant,
    load(){ reads++; return [a,b]; },latest(){ reads++; return b.fingerprint; }};
  if(result===null) assert.throws(()=>resolveConfirmedScope(wire,options));
  else assert.deepEqual(resolveConfirmedScope(Buffer.from(wire+'\\n'),options),result);
  assert.equal(reads,result?.outcome==='answered'?2:0);
  assert.throws(()=>resolveConfirmedScope(wire+' ',options));
}
"""
        rows = []
        for select, confirmed, grant in product(SELECTIONS, SELECTIONS, GRANTS):
            wire = canonical(scope_request("review", self.pin, select))
            result = resolve_scope(wire, grant=grant, **self.ctx) if select == confirmed else None
            rows.append(dict(confirmed=confirmed, grant=grant, wire=wire, result=result))
        subprocess.run(
            [node, "--input-type=module", "-e", script],
            check=True,
            timeout=25,
            input=canonical(dict(a=self.a, b=self.b, rows=rows)).encode(),
            cwd=Path(__file__).resolve().parents[1],
        )
