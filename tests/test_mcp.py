"""Protocol behavior checked through the public module entrypoint on real pipes."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from premisewire import digest, parse

_SOURCE = """wire 1 mcp.demo
source ci tests.pass
source qa tests.pass
source builder build.signed
rule ship release.ready <- tests.pass & build.signed
ci:1 + tests.pass "private evidence, omitted"
"""
_NS = "io.modelcontextprotocol/"
_META = {_NS + "protocolVersion": "2026-07-28", _NS + "clientCapabilities": {}}
_GOAL = "release.ready"


def _request(method, index, meta=None, **params):
    if meta is not None:
        params["_meta"] = meta
    return {"jsonrpc": "2.0", "id": index, "method": method, "params": params}


def _initialize(version="2025-11-25"):
    return _request(
        "initialize",
        0,
        protocolVersion=version,
        clientInfo={"name": "tests", "version": "1"},
        capabilities={},
    )


def _call(index, name="inspect_state", meta=None, **args):
    return _request("tools/call", index, meta, name=name, arguments=args)


_READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class MCPTest(unittest.TestCase):
    def exchange(self, *messages, source=_SOURCE):
        payload = b"".join(
            (m if isinstance(m, bytes) else json.dumps(m).encode("utf-8")) + b"\n" for m in messages
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "demo.pw")
            path.write_text(source, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "premisewire.mcp", str(path)],
                input=payload,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), source)
            self.assertNotIn(b"private evidence", proc.stdout)
            results = [json.loads(line) for line in proc.stdout.splitlines()]
            for message in results:
                self.assertEqual(message["jsonrpc"], "2.0")
                self.assertNotEqual("result" in message, "error" in message)
            return results

    def test_legacy_conversation_is_read_only(self):
        trial = dict(agent="builder", literal="build.signed", goal=_GOAL)
        responses = self.exchange(
            _initialize(),
            _READY,
            _request("ping", 1),
            _request("tools/list", 2),
            _call(3, goal=_GOAL),
            _call(4, "simulate_claim", **trial),
            _call(5, goal=_GOAL),
        )
        self.assertEqual([m["id"] for m in responses], list(range(6)))
        initialized, ping, listing, before, simulated, after = [r["result"] for r in responses]
        self.assertEqual(initialized["protocolVersion"], "2025-11-25")
        self.assertEqual(ping, {})
        self.assertEqual(
            [t["name"] for t in listing["tools"]],
            ["inspect_state", "simulate_claim", "next_question"],
        )
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in listing["tools"]))
        for response in (before, simulated, after):
            self.assertFalse(response["isError"])
            self.assertEqual(
                json.loads(response["content"][0]["text"]),
                response["structuredContent"],
            )
        self.assertEqual(before, after)
        self.assertEqual(before["structuredContent"]["frontier"]["positive"], [["build.signed"]])
        trial_result = simulated["structuredContent"]
        self.assertTrue(trial_result["hypothetical"])
        self.assertEqual(trial_result["snapshot"], digest(*parse(_SOURCE)))
        self.assertEqual(trial_result["snapshot"], before["structuredContent"]["snapshot"])
        self.assertEqual(trial_result["before"], "unknown")
        self.assertEqual(trial_result["status"], "supported")
        self.assertEqual(trial_result["positive"], ["ship"])

    def test_legacy_handshake(self):
        for requested, expected in (
            ("2025-06-18", "2025-06-18"),
            ("2030-01-01", "2025-11-25"),
        ):
            init, premature, repeated = self.exchange(
                _initialize(requested),
                _request("tools/list", 1),
                _READY,
                _initialize(),
            )
            self.assertEqual(init["result"]["protocolVersion"], expected)
            self.assertEqual(premature["error"]["code"], -32602)
            self.assertEqual(repeated["error"]["code"], -32602)

    def test_next_question_optional_inputs_apply_to_one_call(self):
        listing, first, unavailable, again = self.exchange(
            _request("tools/list", 1, _META),
            _call(2, "next_question", _META, goal=_GOAL),
            _call(3, "next_question", _META, goal=_GOAL, unavailable=["build.signed"]),
            _call(4, "next_question", _META, goal=_GOAL, unavailable=[]),
        )
        tool = next(t for t in listing["result"]["tools"] if t["name"] == "next_question")
        schema = tool["inputSchema"]
        self.assertEqual(schema["required"], ["goal"])
        inputs = schema["properties"]["unavailable"]
        self.assertTrue(inputs["uniqueItems"])
        self.assertEqual(inputs["items"]["enum"], ["build.signed", "tests.pass"])
        self.assertEqual(first["result"], again["result"])
        info = first["result"]["structuredContent"]
        self.assertEqual(info, json.loads(first["result"]["content"][0]["text"]))
        self.assertTrue(info["hypothetical"])
        self.assertFalse(info["truncated"])
        self.assertEqual(info["snapshot"], digest(*parse(_SOURCE)))
        self.assertEqual(info["status"], "unknown")
        self.assertEqual(info["question"]["atom"], "build.signed")
        self.assertEqual(info["question"]["sources"], ["builder"])
        self.assertEqual(
            info["question"]["outcomes"],
            {"supported": "supported", "refuted": "unknown", "unchanged": "unknown"},
        )
        held = unavailable["result"]["structuredContent"]
        self.assertEqual(held["snapshot"], info["snapshot"])
        self.assertEqual(held["status"], "unknown")
        self.assertIsNone(held["question"])
        self.assertTrue(held["stable"])

    def test_next_question_validates_arguments_and_recovers(self):
        invalid = [
            None,
            "tests.pass",
            {},
            [True],
            [["tests.pass"]],
            [{}],
            ["!tests.pass"],
            ["build.signed", "build.signed"],
            [_GOAL],
            ["absent"],
        ]
        responses = self.exchange(
            _initialize(),
            _READY,
            _call(1, "next_question"),
            _call(2, "next_question", goal=_GOAL, extra="ignore"),
            _call(3, "inspect_state", goal=_GOAL, unavailable=[]),
            *(
                _call(i, "next_question", goal=_GOAL, unavailable=bad)
                for i, bad in enumerate(invalid, start=4)
            ),
            _call(20, "next_question", goal=_GOAL),
        )
        for response in responses[1:-1]:
            self.assertTrue(response["result"]["isError"])
        self.assertFalse(responses[-1]["result"]["isError"])

    def test_next_question_bounds_conflicting_support_and_keeps_decisive_id(self):
        claims = "".join(f'ci:{i} + tests.pass "private evidence"\n' for i in range(2, 501))
        conflict = _SOURCE + claims + 'qa:1 + !tests.pass "private evidence"\n'
        (response,) = self.exchange(
            _call(1, "next_question", _META, goal="tests.pass"), source=conflict
        )
        result = response["result"]
        self.assertLessEqual(len(result["content"][0]["text"].encode()), 8192)
        info = result["structuredContent"]
        self.assertTrue(info["truncated"])
        self.assertEqual(info["status"], "conflict")
        question = info["question"]
        self.assertEqual(question["positive_count"], 500)
        self.assertEqual(len(question["positive"]), 8)
        self.assertEqual(question["negative_count"], 1)
        self.assertEqual(question["negative"], ["qa:1"])
        self.assertEqual(question["withdrawals"], ["qa:1"])

    def test_next_question_omits_oversized_witness_atomically(self):
        # 119 unknown leaves plus eight intermediate conjunctions and the goal.
        names = [f"a{i:03}" + "x" * 60 for i in range(119)]
        rows = ["wire 1 many", "source ci " + " ".join(names)]
        groups = [f"batch{i}" for i in range(8)]
        for i, group in enumerate(groups):
            body = " & ".join(names[15 * i : 15 * (i + 1)])
            rows.append(f"rule r{i} {group} <- {body}")
        rows.append("rule all done <- " + " & ".join(groups))
        (response,) = self.exchange(
            _call(1, "next_question", _META, goal="done"), source="\n".join(rows)
        )
        result = response["result"]
        self.assertLessEqual(len(result["content"][0]["text"].encode()), 8192)
        info = result["structuredContent"]
        self.assertEqual(info["mode"], "bounded")
        self.assertTrue(info["truncated"])
        self.assertFalse(info["stable"])
        self.assertNotIn("witness", info["question"])
        self.assertIn(info["question"]["atom"], names)
        self.assertEqual(set(info["question"]["outcomes"].values()), {"unknown"})

    def test_modern_discovery_and_per_request_metadata(self):
        version = _NS + "protocolVersion"
        discover, listing, missing, invalid, wrong, trial, final = self.exchange(
            _request("server/discover", "a", _META),
            _request("tools/list", "b", _META),
            _request("tools/list", "c"),
            _request("tools/list", "d", {version: "2026-07-28"}),
            _request("tools/list", "e", {**_META, version: "2099-01-01"}),
            _call(
                "f",
                "simulate_claim",
                _META,
                goal="tests.pass",
                agent="qa",
                literal="!tests.pass",
            ),
            _call("g", meta=_META, goal="tests.pass"),
        )
        self.assertIn("2026-07-28", discover["result"]["supportedVersions"])
        self.assertEqual(listing["result"]["cacheScope"], "private")
        for response in (discover, listing, trial, final):
            self.assertEqual(response["result"]["resultType"], "complete")
            self.assertEqual(response["result"]["_meta"][_NS + "serverInfo"]["name"], "premisewire")
        self.assertEqual(missing["error"]["code"], -32602)
        self.assertEqual(invalid["error"]["code"], -32602)
        self.assertEqual(wrong["error"]["code"], -32022)
        self.assertEqual(wrong["error"]["data"]["requested"], "2099-01-01")
        self.assertEqual(trial["result"]["structuredContent"]["status"], "conflict")
        self.assertEqual(final["result"]["structuredContent"]["status"], "supported")

    def test_distinguish_protocol_errors_from_invalid_claims(self):
        responses = self.exchange(
            _request("unknown", 1, _META),
            _call(2, "unknown", _META),
            _request("tools/call", 3, _META, name="inspect_state", arguments=[]),
            _call(4, meta=_META, goal=_GOAL, extra="value"),
            _call(5, meta=_META, goal=[]),
            _call(
                6,
                "simulate_claim",
                _META,
                goal=_GOAL,
                agent="qa",
                literal="build.signed",
            ),
            _call(7, "simulate_claim", _META, goal=_GOAL, agent="builder", literal=_GOAL),
            _call(8, meta=_META, goal=_GOAL),
        )
        self.assertEqual([r["error"]["code"] for r in responses[:3]], [-32601, -32602, -32602])
        for error in responses[3:7]:
            self.assertTrue(error["result"]["isError"])
        self.assertFalse(responses[-1]["result"]["isError"])

    def test_line_errors_recover_without_losing_next_request(self):
        responses = self.exchange(
            b'{"id":',
            b'{"id":1,"id":2}',
            b"\xff",
            b"x" * 131072,
            [],
            _request("tools/list", True),
            _request("tools/list", None),
            {"jsonrpc": "2.0", "method": "notifications/cancelled"},
            _call(5, meta=_META, goal="tests.pass"),
        )
        self.assertEqual(
            [r["error"]["code"] for r in responses[:-1]],
            [-32700] * 3 + [-32600] * 4,
        )
        self.assertEqual(responses[-1]["id"], 5)

    def test_hypothetical_withdrawals_in_read_only_inspection(self):
        source = (
            _SOURCE.replace("rule ship", "rule fail !release.ready <- !tests.pass\nrule ship")
            + 'builder:1 + build.signed "Build"\nqa:1 + !tests.pass "Fail"\n'
        )
        (response,) = self.exchange(_call(1, meta=_META, goal=_GOAL), source=source)
        result = response["result"]["structuredContent"]
        self.assertEqual(result["withdrawal_count"], 2)
        self.assertEqual(
            result["withdrawals"],
            [
                {"id": "ci:1", "status": "refuted"},
                {"id": "qa:1", "status": "supported"},
            ],
        )
        self.assertFalse(result["hypothetical"])
        self.assertEqual(result["status"], "unknown")

    def test_withdrawals_respect_summary_budget(self):
        atoms = [f"check{i}" for i in range(12)]
        rows = [
            "wire 1 long",
            "source ci " + " ".join(atoms),
            "rule all done <- " + " & ".join(atoms),
        ]
        rows.extend(f'ci:{i} + {a} "Observation"' for i, a in enumerate(atoms, 1))
        (response,) = self.exchange(_call(1, meta=_META, goal="done"), source="\n".join(rows))
        info = response["result"]["structuredContent"]
        self.assertEqual(info["withdrawal_count"], 12)
        self.assertEqual(len(info["withdrawals"]), 8)
        self.assertTrue(info["truncated"])

    def test_context_bounds(self):
        repeated = "".join(f'ci:{i} + tests.pass "Run {i}"\n' for i in range(2, 15))
        (response,) = self.exchange(
            _call(1, meta=_META, goal="tests.pass"),
            source=_SOURCE + repeated,
        )
        summary = response["result"]["structuredContent"]
        self.assertTrue(summary["truncated"])
        self.assertEqual(len(summary["positive"]), 8)

    def test_large_conjunctions_never_report_partial_requirements(self):
        names = [f"item{i}." + "x" * 50 for i in range(96)]
        rows = ["wire 1 complex", "source ci " + " ".join(names)]
        for i in range(6):
            body = " & ".join(names[16 * i : 16 * (i + 1)])
            rows.append(f"rule path{i} done <- {body}")
        (response,) = self.exchange(_call(1, meta=_META, goal="done"), source="\n".join(rows))
        summary = response["result"]["structuredContent"]
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["status"], "unknown")
        for field in ("frontier", "rules", "premises"):
            self.assertNotIn(field, summary)
