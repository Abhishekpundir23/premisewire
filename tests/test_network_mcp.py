"""End-to-end trace CLI and the read-only MCP interface over stdio."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from premisewire import WireError, canonical, check_followup, trace_network, verify_reply
from premisewire.mcp import _Trace

_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B = (_EXAMPLE / (k + ".pwn") for k in ("before", "after"))
_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


def _call(name, **arguments):
    return dict(method="tools/call", params=dict(name=name, arguments=arguments))


class TraceCommands(unittest.TestCase):
    def cli(self, *commands, data="", code=0):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", *commands],
            capture_output=True,
            input=data,
            encoding="utf-8",
            timeout=12,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        self.assertNotIn("Run 29", run.stdout)
        if code == 2:
            self.assertTrue(run.stderr)
            self.assertFalse(run.stdout)
        else:
            self.assertEqual(run.stderr, "")
        return run.stdout

    def test_capture_compare_explain_verify_and_status(self):
        expected = trace_network(_A.read_text(), _B.read_text())
        self.assertEqual(self.cli("network", _A), canonical(expected["before"]) + "\n")
        report = self.cli("trace", _A, _B, "--fail-on-review", code=1)
        self.assertEqual(report, canonical(expected) + "\n")
        self.assertEqual(report, self.cli("trace", "-", _B, data=_A.read_text()))
        self.assertIn("4 of 6 recommendations", self.cli("trace", _A, _B, "--format", "html"))
        flags = ("verify-trace", "-", "--before", _A, "--after", _B)
        verified = json.loads(self.cli(*flags, data=report))
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["review"], expected["review"])
        self.cli(*flags, data=canonical(expected | {"review": []}), code=2)
        self.cli(*flags, data='{"nodes":{},"nodes":{}}', code=2)
        repeat = json.loads(self.cli("trace", _B, _B, "--fail-on-review"))
        self.assertFalse(repeat["review"])
        why = json.loads(self.cli("why-network", _A, _B, "coordinator"))
        self.assertEqual(why["sets"], [["build:checks.pass"]])

    def test_missing_inputs_are_explicit(self):
        flags = ("--unavailable", "qa", "--unavailable", "release")
        report = self.cli("trace", _A, _B, *flags)
        self.assertEqual(json.loads(report)["after"], json.loads(self.cli("network", _B, *flags)))
        verify = ("verify-trace", "-", "--before", _A, "--after", _B)
        self.cli(*verify, data=report, code=2)
        self.cli(*verify, *flags, data=report)
        for args in (
            ("why-network", _A, _B, "coordinator", *flags),
            ("trace", "-", "-"),
            ("mcp-trace", "-", _A),
            ("network", _B, "--unavailable", "absent"),
            ("mcp-trace", _B, _A),
            ("verify-trace", "-", "--before", "-", "--after", _B),
        ):
            self.cli(*args, code=2)

    def exchange(self, flags, requests):
        messages = []
        for i, request in enumerate(requests):
            params = request.get("params", {}) | {"_meta": _META}
            messages.append(canonical(dict(request, jsonrpc="2.0", id=i, params=params)))
        raw = self.cli("mcp-trace", _A, _B, *flags, data="\n".join(messages) + "\n")
        self.assertNotIn("ci:1", raw)
        self.assertNotIn("different branch", raw)
        results = [json.loads(line)["result"] for line in raw.splitlines()]
        self.assertEqual(len(results), len(requests))
        for result in results:
            if "structuredContent" in result:
                text = result["content"][0]["text"]
                self.assertEqual(json.loads(text), result["structuredContent"])
                self.assertLessEqual(len(text.encode()), 8192)
        return results

    def test_discovery_repeated_access_and_parameter_boundaries(self):
        listing, summary, first, again, qa, *bad = self.exchange(
            [],
            [
                {"method": "tools/list"},
                _call("list_decisions"),
                _call("inspect_decision", node="coordinator"),
                _call("inspect_decision", node="coordinator"),
                _call("inspect_decision", node="qa"),
                _call("list_decisions", path="x"),
                _call("inspect_decision"),
                _call("inspect_decision", node="oops"),
                _call("inspect_decision", node="build", unavailable=[]),
            ],
        )
        self.assertEqual(
            {t["name"] for t in listing["tools"]},
            {"list_decisions", "inspect_decision", "check_followup"},
        )
        for tool in listing["tools"]:
            self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertTrue(all(b["isError"] for b in bad))
        self.assertEqual(first, again)
        outcome = first["structuredContent"]
        self.assertEqual(outcome["example"], ["build:checks.pass"])
        self.assertEqual(outcome["via"], ["qa", "release"])
        self.assertEqual(outcome["origins"], ["build"])
        self.assertEqual(outcome["after_snapshot"], summary["structuredContent"]["after_snapshot"])
        self.assertEqual(qa["structuredContent"]["state"], "renew")
        self.assertNotIn("example", qa["structuredContent"])

    def test_check_step_without_exposing_sources_or_executing_proposals(self):
        listing, first, next_step, abstain, no_proposal, again, *bad = self.exchange(
            [],
            [
                {"method": "tools/list"},
                _call("check_followup", node="qa", proposed="keep"),
                _call("check_followup", node="qa", proposed="refresh"),
                _call("check_followup", node="qa", proposed="abstain"),
                _call("check_followup", node="coordinator"),
                _call("check_followup", node="qa", proposed="keep"),
                _call("check_followup", node="qa", proposed="approve"),
                _call("check_followup", node="qa", proposed=None),
                _call("check_followup", node="qa", report={}),
                _call("check_followup", node="qa", unavailable=[]),
                _call("check_followup", proposed="refresh"),
                _call("check_followup", node="missing"),
            ],
        )
        tool = next(t for t in listing["tools"] if t["name"] == "check_followup")
        schema = tool["inputSchema"]
        self.assertEqual(schema["required"], ["node"])
        self.assertEqual(
            schema["properties"]["proposed"]["enum"],
            ["keep", "refresh", "withdraw", "pause", "request", "abstain"],
        )
        pair = {"before": _A.read_text(), "after": _B.read_text()}
        expected = check_followup(trace_network(**pair), "qa", proposed="keep", **pair)
        self.assertEqual(first["structuredContent"], expected)
        self.assertFalse(first["isError"])
        self.assertFalse(first["structuredContent"]["matches"])
        self.assertTrue(next_step["structuredContent"]["matches"])
        self.assertFalse(abstain["structuredContent"]["matches"])
        self.assertEqual(no_proposal["structuredContent"]["action"], "withdraw")
        self.assertIsNone(no_proposal["structuredContent"]["matches"])
        self.assertEqual(first, again)
        self.assertTrue(all(item["isError"] and "structuredContent" not in item for item in bad))

    def test_followup_requires_prior_support_and_reports_blocking_sources(self):
        result = self.exchange(
            ["--unavailable", "qa"],
            [_call("check_followup", node="coordinator", proposed="request")],
        )[0]["structuredContent"]
        self.assertEqual(result["missing"], ["qa"])
        self.assertIsNone(result["after"])
        self.assertTrue(result["matches"])
        endpoint = _Trace(_B.read_text(), _B.read_text(), ())
        with self.assertRaisesRegex(WireError, "previously supported"):
            endpoint.call("check_followup", {"node": "coordinator"})

    def test_host_selects_one_reply_and_client_cannot_replace_it(self):
        flags = ["--reply-for", "qa", "--request", "review-42"]
        listing, first, changed_node, changed_request, again = self.exchange(
            flags,
            [
                {"method": "tools/list"},
                _call("get_reply"),
                _call("get_reply", node="docs"),
                _call("get_reply", request="other"),
                _call("get_reply"),
            ],
        )
        tool = next(t for t in listing["tools"] if t["name"] == "get_reply")
        self.assertEqual(tool["inputSchema"]["properties"], {})
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertEqual(first, again)
        self.assertTrue(changed_node["isError"] and changed_request["isError"])
        text = first["content"][0]["text"]
        self.assertEqual(text, canonical(first["structuredContent"]))
        latest = (_EXAMPLE / "latest.pwn").read_text()
        result = verify_reply(
            text,
            "qa",
            request="review-42",
            before=_A.read_text(),
            reviewed=_B.read_text(),
            latest=latest,
        )
        self.assertEqual(result["state"], "stale")
        self.assertTrue(result["same_action"])
        for bad in (
            flags[:2],
            flags[2:],
            [*flags, "--unavailable", "qa"],
            ["--reply-for", "missing", "--request", "review-42"],
        ):
            self.cli("mcp-trace", _A, _B, *bad, code=2)

    def test_outage_does_not_return_a_stale_verdict(self):
        result = self.exchange(["--unavailable", "build"], [_call("inspect_decision", node="qa")])[
            0
        ]
        info = result["structuredContent"]
        self.assertIsNone(info["after"])
        self.assertEqual(info["missing"], ["build"])
        self.assertEqual(info["state"], "blocked")
        self.assertNotIn("example", info)

    def test_maximum_length_identifiers_do_not_split_a_joint_explanation(self):
        def source(later, count):
            rows = ["network 1 batch"]
            for i in range(count):
                node = f"n{i:02d}" + "a" * 45
                atom = "u" * 64
                rows.extend([f"node {node} {atom}", f"wire 1 agent.{i}", f"source ci {atom}"])
                if later:
                    rows.append(f'ci:1 + {atom} "CI"')
            rows.append("node reader ready")
            rows.extend(f"use n{i:02d}" + "a" * 45 + f" as t{i}" for i in range(count))
            rows.extend(
                ["wire 1 reader", "rule go ready <- " + " & ".join(f"t{i}" for i in range(16))]
            )
            rows.extend(f"rule deny{i} !ready <- !t{i}" for i in range(16, count))
            return "\n".join(rows)

        for count in (16, 31):
            endpoint = _Trace(source(False, count), source(True, count), ())
            result = endpoint.call("inspect_decision", {"node": "reader"})
            self.assertLessEqual(len(canonical(result)), 8192)
            self.assertEqual(len(result["origins"]), count)
            if count == 16:
                self.assertTrue(result["minimum"])
                self.assertEqual(len(result["example"]), 16)
            else:
                self.assertFalse(result["minimum"])
                self.assertIsNone(result["example"])
