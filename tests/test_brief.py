"""The independently replayed answer survives disagreements and malformed proposals."""

import json
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    ReplyInbox,
    WireError,
    assess_acceptance,
    canonical,
    issue_reply,
    present_acceptance,
)
from premisewire.mcp import _Brief

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{name}.pwn" for name in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (p.read_text(encoding="utf-8") for p in (_A, _B, _C))


def _example(*, before=_BEFORE, destination="desk"):
    with TemporaryDirectory() as folder:
        box = ReplyInbox(Path(folder) / "source.db")
        box.publish(_REVIEWED, expected_revision=0)
        args = dict(before=before, reviewed=_REVIEWED, node="qa", request="qa-29")
        box.register(**args, authority="builds", archive=destination)
        record = box.deliver(issue_reply(**args), request="qa-29")["acceptance"]
        trusted = dict(
            **args,
            authority="builds",
            destination=destination,
            accepted=_REVIEWED,
            revision=1,
            latest=_LATEST,
            latest_revision=2,
        )
        return record, trusted


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.record, self.trusted = _example()
        self.brief = present_acceptance(self.record, **self.trusted)
        self.claim = self.brief["claim"]

    def proposal(self, proposal, outcome, fields=()):
        saved = canonical(self.record)
        actual = present_acceptance(self.record, proposal=proposal, **self.trusted)
        self.assertEqual(
            actual, self.brief | dict(comparison=dict(outcome=outcome, differences=list(fields)))
        )
        self.assertEqual(canonical(self.record), saved)
        return actual

    def test_current_decision_binds_the_record_and_the_verified_publication(self):
        assessment = assess_acceptance(self.record, **self.trusted)
        self.assertEqual(assessment["at_acceptance"]["decision"], "rely")
        self.assertEqual(self.brief["format"], "premisewire/brief/1")
        self.assertEqual(self.brief["assessment"], assessment)
        self.assertEqual(self.brief["comparison"], dict(outcome="absent", differences=[]))
        bound = canonical(["premisewire/claim/1", self.record["id"], assessment]).encode()
        self.assertEqual(
            self.claim,
            dict(
                format="premisewire/claim/1",
                request="qa-29",
                node="qa",
                time="now",
                revision=2,
                decision="refresh",
                citation=sha256(bound).hexdigest(),
            ),
        )
        self.assertIn("new citation", self.brief["explanation"])
        self.assertNotIn("Run 29", canonical(self.brief))
        for proposal in (self.claim, canonical(self.claim), canonical(self.claim).encode() + b"\n"):
            self.proposal(proposal, "matched")

    def test_cannot_substitute_route_or_other_review_of_identical_endpoint(self):
        # Same target, verdict, revision and endpoints. A different baseline
        # changes only the accepted reply, which the assessment does not carry.
        baseline = _BEFORE.replace(
            "node support", 'editor:2 + typo "Typo in a draft for next month"\nnode support'
        )
        alt_record, alt_trusted = _example(before=baseline)
        self.assertNotEqual(alt_record["id"], self.record["id"])
        self.assertEqual(assess_acceptance(alt_record, **alt_trusted), self.brief["assessment"])
        for record, trusted in (_example(destination="other"), (alt_record, alt_trusted)):
            new = present_acceptance(record, **trusted, proposal=self.claim)
            self.assertEqual(new["comparison"], dict(outcome="mismatch", differences=["citation"]))
            self.assertNotEqual(new["claim"]["citation"], self.claim["citation"])

    def test_wrong_answer_or_time_never_supplants_the_host_explanation(self):
        for key, value in (
            ("request", "another"),
            ("decision", "rely"),
            ("time", "at_acceptance"),
            ("revision", 1),
            ("node", "release"),
            ("citation", "a" * 64),
            ("decision", "abstain"),
        ):
            self.proposal(self.claim | {key: value}, "mismatch", [key])
        self.proposal(
            self.claim
            | dict(decision="wait", revision=None, request="other", time="at_acceptance"),
            "mismatch",
            ["decision", "request", "revision", "time"],
        )

    def test_rejects_malformed_or_unbound_proposals_without_echoing_them(self):
        raw = canonical(self.claim)
        for invalid in (
            {},
            False,
            1,
            [],
            b"\xff",
            "null",
            "\ud800",
            raw + "\n\n",
            raw + "\r\n",
            raw.replace('":', '": '),
            raw.replace('"revision":2', '"revision":2.0'),
            raw.replace('"revision":2', '"revision":1,"revision":2'),
            "x" * 513,
            self.claim | dict(note="private draft"),
            self.claim | dict(format="other"),
            self.claim | dict(node="QA"),
            self.claim | dict(request="qa" * 25),
            self.claim | dict(citation="B" * 64),
            self.claim | dict(time="today"),
            self.claim | dict(decision=["rely"]),
            self.claim | dict(revision=True),
            self.claim | dict(revision=2**53),
            self.claim | dict(revision=0),
            self.claim | dict(revision=2.0),
            self.claim | dict(request="a\n"),
            *({k: v for k, v in self.claim.items() if k != skip} for skip in self.claim),
        ):
            with self.subTest(value=repr(invalid)[:50]):
                self.proposal(invalid, "invalid")

    def test_restoration_missing_inputs_and_older_checks(self):
        for fields, decision, differences in (
            (dict(latest_revision=4), "refresh", ["citation", "revision"]),
            (
                dict(latest_revision=3, latest_unavailable=["build"]),
                "wait",
                ["citation", "decision", "revision"],
            ),
            (dict(latest=None, latest_revision=None), "wait", ["citation", "decision", "revision"]),
        ):
            result = present_acceptance(self.record, proposal=self.claim, **(self.trusted | fields))
            self.assertEqual(result["claim"]["decision"], decision)
            self.assertEqual(
                result["comparison"], dict(outcome="mismatch", differences=differences)
            )
            if decision == "wait":
                self.assertIn("Wait", result["explanation"])
            if fields.get("latest_revision") == 4:
                self.assertEqual(
                    result["assessment"]["now"]["snapshot"],
                    self.brief["assessment"]["now"]["snapshot"],
                )
        for fields in (
            dict(latest_revision=1),
            dict(latest_revision=False),
            dict(expected_latest="f" * 64),
            dict(request="wrong"),
        ):
            with self.assertRaises(WireError):
                present_acceptance(self.record, proposal=b"invalid", **(self.trusted | fields))
        with self.assertRaises(WireError):
            present_acceptance(
                self.record | dict(id="f" * 64),
                proposal=self.claim,
                **(self.trusted | dict(latest=None, latest_revision=None)),
            )

    def test_mcp_snapshot_cannot_be_mutated_by_an_earlier_consumer(self):
        snap = _Brief(self.record, **self.trusted)
        copy = snap.call("get_brief", {})
        copy["assessment"]["now"]["decision"] = "rely"
        copy["claim"].clear()
        self.record.clear()
        self.assertEqual(snap.call("get_brief", {}), self.brief)


class BriefCliTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        record, trusted = _example()
        self.brief = present_acceptance(record, **trusted)
        self.record = Path(folder.name) / "acceptance"
        self.record.write_bytes(canonical(record).encode())
        self.active = ("--latest", _C, "--latest-revision", "2")

    def invoke(self, op, *options, data=b"", error=False):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "premisewire",
                "archive",
                op,
                self.record,
                "--authority",
                "builds",
                "--destination",
                "desk",
                "--request",
                "qa-29",
                "--node",
                "qa",
                "--before",
                _A,
                "--reviewed",
                _B,
                "--accepted",
                _B,
                "--revision",
                "1",
                *options,
            ],
            input=data,
            capture_output=True,
            timeout=10,
        )
        if error:
            self.assertEqual(proc.returncode, 2)
            self.assertNotIn(b"Traceback", proc.stderr)
            self.assertTrue(proc.stderr)
            self.assertFalse(proc.stdout)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(proc.stderr)
            return [json.loads(line) for line in proc.stdout.splitlines()]

    def test_archive_present(self):
        self.assertEqual(self.invoke("present", *self.active), [self.brief])
        for wire, outcome in (
            (canonical(self.brief["claim"]).encode(), "matched"),
            (b"x" * 8192, "invalid"),
        ):
            got = self.invoke("present", *self.active, "--proposal", "-", data=wire)
            self.assertEqual(
                got, [self.brief | dict(comparison=dict(outcome=outcome, differences=[]))]
            )
        self.invoke(
            "present", "--latest", "-", "--latest-revision", "2", "--proposal", "-", error=True
        )
        self.invoke("present", "--unreachable", "--latest-revision", "2", error=True)
        self.assertEqual(self.invoke("present", "--unreachable")[0]["claim"]["decision"], "wait")

    def test_mcp_stdio_scope_is_host_only_and_immutable(self):
        meta = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
        }

        def rpc(i, method, **params):
            return canonical(
                dict(jsonrpc="2.0", id=i, method=method, params=dict(_meta=meta, **params))
            )

        def call(i, **args):
            return rpc(i, "tools/call", name="get_brief", arguments=args)

        raw = canonical(self.brief["claim"])
        messages = [
            rpc(1, "tools/list"),
            call(2),
            call(3, proposal=raw),
            call(4, proposal=raw.replace("refresh", "rely")),
            call(5, proposal="private draft"),
            call(6, request="elsewhere"),
            call(7, proposal={}),
            call(8),
        ]
        data = ("\n".join(messages) + "\n").encode()
        replies = self.invoke("mcp", *self.active, data=data)
        results = [r["result"] for r in replies]
        (tool,) = results[0]["tools"]
        self.assertEqual(tool["name"], "get_brief")
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertEqual(set(tool["inputSchema"]["properties"]), {"proposal"})
        self.assertEqual(set(tool["outputSchema"]["required"]), self.brief.keys())
        self.assertNotIn("private draft", canonical(replies))
        for i, outcome in [
            (1, "absent"),
            (2, "matched"),
            (3, "mismatch"),
            (4, "invalid"),
            (7, "absent"),
        ]:
            actual = results[i]["structuredContent"]
            self.assertFalse(results[i]["isError"])
            self.assertEqual(json.loads(results[i]["content"][0]["text"]), actual)
            self.assertEqual(
                actual,
                self.brief
                | dict(
                    comparison=dict(outcome=outcome, differences=["decision"] if i == 3 else [])
                ),
            )
        self.assertTrue(results[5]["isError"])
        self.assertTrue(results[6]["isError"])
        self.invoke("mcp", "--latest", "-", "--latest-revision", "2", data=data, error=True)
        self.invoke("mcp", *self.active, "--expect-latest", "0" * 64, data=data, error=True)
