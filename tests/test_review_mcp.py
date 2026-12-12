"""Exercise opt-in review discovery and calls through both public stdio entry points."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from premisewire import WireError, digest, parse, review
from premisewire.mcp import serve

_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
_SOURCE = """wire 1 batch
source dispatch sent
source broker accepted
rule done complete <- sent & accepted
broker:1 + accepted "Private evidence"
"""


def _message(i, method="tools/call", *, modern=True, **fields):
    if modern:
        fields["_meta"] = _META
    if method == "tools/call":
        fields.setdefault("name", "inspect_review")
    return {"jsonrpc": "2.0", "method": method, "id": i, "params": fields}


class ReviewMCPTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name, "base.pw")
        self.draft = Path(temp.name, "draft.json")
        self.edits = Path(temp.name, "edits.json")
        self.args = ["--proposal", self.draft]
        self.prepare(_SOURCE, "dispatch", 3)

    def prepare(self, source, writer, count):
        self.source = source
        self.base.write_text(source, encoding="utf-8")
        self.proposal = {
            "format": "premisewire/review/1",
            "digest": digest(*parse(source)),
            "goal": "complete",
            "reports": [
                dict(id=f"{writer}:{i}", atom="sent", reading="yes", text="Private text", ref=None)
                for i in range(1, count + 1)
            ],
        }
        self.draft.write_text(json.dumps(self.proposal))

    def decisions(self, choices):
        key = review(*parse(self.source), self.proposal)["review_id"]
        self.edits.write_text(json.dumps({"review_id": key, "choices": choices}))
        return [*self.args, "--decisions", self.edits]

    def exchange(self, args, *messages, module=False, code=0):
        entry = ["premisewire.mcp"] if module else ["premisewire", "mcp"]
        paths = [p for p in (self.base, self.draft, self.edits) if p.exists()]
        before = [p.read_bytes() for p in paths]
        run = subprocess.run(
            [sys.executable, "-m", *entry, self.base, *args],
            input="".join(json.dumps(m) + "\n" for m in messages).encode(),
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertEqual([p.read_bytes() for p in paths], before)
        self.assertNotIn(b"Private", run.stdout)
        if code:
            self.assertEqual(run.stdout, b"")
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertTrue(run.stderr)
        return [json.loads(line) for line in run.stdout.splitlines()]

    def summary(self, response):
        result = response["result"]
        self.assertFalse(result["isError"])
        data = result["structuredContent"]
        text = result["content"][0]["text"]
        self.assertEqual(json.loads(text), data)
        self.assertLessEqual(len(text.encode()), 8192)
        for key in ("reports", "targets", "target_text", "target_literals", "issues", "choices"):
            self.assertNotIn(key, data)
        return data

    def test_modern_opt_in_no_arguments_and_no_effect_on_state(self):
        listing, disabled = self.exchange([], _message(1, "tools/list"), _message(2))
        self.assertEqual(len(listing["result"]["tools"]), 3)
        self.assertEqual(disabled["error"]["code"], -32602)
        bad = [{"goal": "sent"}, {"path": "other.json"}, {"choices": {}}, {"proposal": {}}]
        listing, *calls, state, again = self.exchange(
            self.args,
            _message(1, "tools/list"),
            _message(2),
            *(_message(i, arguments=args) for i, args in enumerate(bad, 3)),
            _message(7, name="inspect_state", arguments={"goal": "complete"}),
            _message(8, arguments={}),
        )
        tool = listing["result"]["tools"][-1]
        self.assertEqual(tool["name"], "inspect_review")
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertFalse(tool["inputSchema"]["additionalProperties"])
        self.assertEqual(tool["inputSchema"]["properties"], {})
        for invalid in calls[1:]:
            self.assertTrue(invalid["result"]["isError"])
        info = self.summary(calls[0])
        self.assertEqual(self.summary(again), info)
        self.assertEqual(info["status"], "unknown")
        self.assertEqual(info["proposed"], info["preview"])
        self.assertEqual(info["proposed"], "supported")
        self.assertEqual(info["pending_count"], 3)
        self.assertTrue(info["hypothetical"])
        self.assertEqual(info["next"], "dispatch:3")
        self.assertEqual(state["result"]["structuredContent"]["status"], info["status"])
        self.assertEqual(state["result"]["structuredContent"]["snapshot"], info["snapshot"])

    def test_legacy_keeps_joint_change_and_condition(self):
        args = self.decisions(
            {
                "dispatch:1": {"reading": "unclear", "ref": None},
                "dispatch:3": {"reading": "withdraw", "ref": "report:dispatch:2"},
            }
        )
        _, response = self.exchange(
            args,
            _message(
                0,
                "initialize",
                modern=False,
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo={"name": "test", "version": "1"},
            ),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            _message(1, modern=False, arguments={}),
            module=True,
        )
        info = self.summary(response)
        self.assertEqual(info["review_id"], json.loads(self.edits.read_text())["review_id"])
        self.assertEqual(info["preview"], "unknown")
        self.assertEqual(info["change"], {"reports": ["dispatch:1", "dispatch:3"], "minimum": True})
        self.assertEqual(info["requires_assertion"], ["dispatch:2"])
        self.assertTrue(info["settled"])
        self.assertEqual(info["possible"], ["unknown"])

    def test_invalid_target_and_deferred_choice_are_identifiable(self):
        self.proposal["reports"][-1]["reading"] = "withdraw"
        self.draft.write_text(json.dumps(self.proposal))
        args = self.decisions({"dispatch:1": {"reading": "unresolved", "ref": None}})
        info = self.summary(self.exchange(args, _message(1))[0])
        self.assertEqual(info["unresolved_count"], 1)
        self.assertEqual(info["pending_count"], 2)
        self.assertEqual(info["proposed_issue_count"], 1)
        self.assertEqual(info["issue_count"], 1)
        self.assertIsNone(info["preview"])
        self.assertIsNone(info["proposed"])

    def test_no_condition_omitted_at_report_limit(self):
        writer = "d" * 48
        self.prepare(_SOURCE.replace("dispatch", writer), writer, 32)
        args = self.decisions(
            {
                f"{writer}:{i + 16}": {"reading": "withdraw", "ref": f"report:{writer}:{i}"}
                for i in range(1, 17)
            }
        )
        info = self.summary(self.exchange(args, _message(1))[0])
        self.assertEqual(info["report_count"], 32)
        self.assertEqual(info["requires_assertion"], [f"{writer}:{i}" for i in range(1, 17)])
        self.assertEqual(len(info["change"]["reports"]), 16)

    def test_reject_invalid_files_before_first_request(self):
        self.edits.write_text('{"review_id":"stale","choices":{}}')
        for args in (
            ["--decisions", self.edits],
            [*self.args, "--decisions", self.edits],
            ["--proposal", "-"],
            [*self.args, "--decisions", "-"],
        ):
            with self.subTest(args=args):
                self.exchange(args, _message(1), code=2)
        for bad in ("null", '{"goal":"a","goal":"b"}', json.dumps(self.proposal | {"digest": ""})):
            self.draft.write_text(bad)
            self.exchange(self.args, _message(1), code=2, module=True)
        with self.assertRaises(WireError):
            serve(self.source, decisions={})
