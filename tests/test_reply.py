"""A delayed reply must still cite the right evidence when it reaches its target."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from premisewire import (
    WireError,
    canonical,
    capture_network,
    issue_reply,
    trace_network,
    verify_reply,
)
from premisewire.reply import MAX_REPLY

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / (k + ".pwn") for k in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (file.read_text(encoding="utf-8") for file in (_A, _B, _C))
_PAIR = dict(before=_BEFORE, reviewed=_REVIEWED, request="review-42", node="qa")
_TRIPLE = dict(_PAIR, latest=_LATEST)
_BASE = """network 1 visit
node desk clear
wire 1 schedule
source clerk clear note
clerk:1 + clear "Confirmed"
"""


class ReplyTest(unittest.TestCase):
    def test_same_step_and_verdict_twice_but_the_evidence_changed(self):
        before, middle, last = map(capture_network, (_BEFORE, _REVIEWED, _LATEST))
        reply = issue_reply(**_PAIR)
        expected = {
            "format": "premisewire/reply/1",
            "request": "review-42",
            "node": "qa",
            "before_snapshot": before["fingerprint"],
            "reviewed_snapshot": middle["fingerprint"],
            "before_receipt": before["nodes"]["qa"]["receipt"],
            "reviewed_receipt": middle["nodes"]["qa"]["receipt"],
            "status": "supported",
            "action": "refresh",
        }
        self.assertEqual(reply, expected)
        delivery = verify_reply(reply, **_TRIPLE)
        self.assertEqual(
            delivery,
            {
                "format": "premisewire/delivery/1",
                "request": "review-42",
                "node": "qa",
                "before_snapshot": before["fingerprint"],
                "reviewed_snapshot": middle["fingerprint"],
                "latest_snapshot": last["fingerprint"],
                "reviewed_receipt": middle["nodes"]["qa"]["receipt"],
                "latest_receipt": last["nodes"]["qa"]["receipt"],
                "reviewed_status": "supported",
                "latest_status": "supported",
                "issued_action": "refresh",
                "required_action": "refresh",
                "same_snapshot": False,
                "same_action": True,
                "state": "stale",
                "current": False,
                "origins": ["build"],
                "missing": [],
            },
        )
        self.assertEqual(reply, expected)
        for text in (canonical(reply), canonical(delivery)):
            self.assertNotIn("Run 29", text)
            self.assertNotIn("Lab approved", text)
            self.assertNotIn("ci:1", text)

    def test_late_older_reply_cannot_fill_a_newer_request(self):
        new = dict(_TRIPLE, reviewed=_LATEST, request="review-43")
        first = issue_reply(**_PAIR)
        second = issue_reply(_BEFORE, _LATEST, "qa", request="review-43")
        self.assertTrue(verify_reply(second, **new)["current"])
        for row, record in ((new, first), (_TRIPLE, second)):
            with self.assertRaises(WireError):
                verify_reply(record, **row)
        self.assertFalse(verify_reply(first, **_TRIPLE)["current"])
        self.assertTrue(verify_reply(second, **new)["current"])

    def test_available_unknown_conflict_and_refuted_reports_are_distinct(self):
        unknown = _BASE + 'clerk:2 - clerk:1 "Needs review"\n'
        conflict = _BASE + 'clerk:2 + !clear "Conflicting schedule"\n'
        refuted = unknown + 'clerk:3 + !clear "Busy"\n'
        for source, status, action in (
            (_BASE, "supported", "keep"),
            (unknown, "unknown", "pause"),
            (conflict, "conflict", "pause"),
            (refuted, "refuted", "withdraw"),
        ):
            params = dict(before=_BASE, reviewed=source, node="desk", request="day1")
            reply = issue_reply(**params)
            self.assertEqual((reply["status"], reply["action"]), (status, action))
            self.assertTrue(verify_reply(reply, **params, latest=source)["current"])
            if source != _BASE:
                with self.assertRaisesRegex(WireError, "previously supported"):
                    issue_reply(source, source, "desk", request="day1")
        # Distinct unsupported states can prescribe the same pause.
        restored = unknown + 'clerk:3 + !clear "Busy"\nclerk:4 + clear "Open"\n'
        pair = dict(before=_BASE, reviewed=unknown, node="desk", request="day1")
        result = verify_reply(issue_reply(**pair), **pair, latest=restored)
        self.assertTrue(result["same_action"])
        self.assertFalse(result["current"])
        self.assertEqual(result["latest_status"], "conflict")

    def test_intermediate_changes_and_out_of_scope_writes(self):
        pair = dict(before=_BASE, reviewed=_BASE, node="desk", request="first")
        r = issue_reply(**pair)
        dispute = _BASE + 'clerk:2 + !clear "Check"\n'
        reviewed = verify_reply(r, **pair, latest=dispute)
        self.assertEqual(reviewed["required_action"], "pause")
        self.assertFalse(reviewed["current"])
        for later in (dispute + 'clerk:3 - clerk:2 "Error"\n', _BASE + 'clerk:2 + note "FYI"\n'):
            check = verify_reply(r, **pair, latest=later)
            self.assertTrue(check["current"])
            self.assertFalse(check["same_snapshot"])
            self.assertFalse(check["origins"])
        replacement = _BASE + 'clerk:2 - clerk:1 "New source"\nclerk:3 + clear "Confirmed"\n'
        replaced = verify_reply(r, **pair, latest=replacement)
        self.assertFalse(replaced["current"])
        self.assertEqual(replaced["required_action"], "refresh")
        self.assertEqual(replaced["origins"], ["desk"])

    def test_missing_writers_at_both_stages_and_recovery(self):
        for unavailable in (["build"], ["qa"]):
            with self.assertRaisesRegex(WireError, "missing"):
                issue_reply(**_PAIR, unavailable=unavailable)
        reply = issue_reply(**_PAIR, unavailable=iter(["docs"]))
        with self.assertRaisesRegex(WireError, "differs"):
            verify_reply(reply, **_TRIPLE)
        args = dict(_PAIR, latest=_REVIEWED, reviewed_unavailable=["docs"])
        blocked = verify_reply(reply, **args, unavailable=iter(["qa", "build", "docs"]))
        self.assertEqual(blocked["state"], "blocked")
        self.assertIsNone(blocked["latest_receipt"])
        self.assertIsNone(blocked["latest_status"])
        self.assertEqual(blocked["missing"], ["build", "qa"])
        self.assertEqual(blocked["required_action"], "request")
        self.assertFalse(blocked["current"])
        restored = verify_reply(reply, **args, unavailable=["release"])
        self.assertEqual(restored["state"], "current")
        self.assertFalse(restored["same_snapshot"])
        self.assertEqual(restored["origins"], [])
        self.assertEqual(
            verify_reply(reply, **_TRIPLE, reviewed_unavailable=["docs"])["state"], "stale"
        )

    def test_diamond_has_only_one_origin_and_preserves_other_changes(self):
        args = dict(_PAIR, node="coordinator")
        reply = issue_reply(**args)
        result = verify_reply(reply, **args, latest=_LATEST)
        self.assertEqual(result["origins"], ["build"])
        self.assertEqual(result["issued_action"], "withdraw")
        self.assertEqual(result["required_action"], "refresh")
        changed = _LATEST.replace("\nnode release ", 'lab:2 - lab:1 "Expired"\n\nnode release ')
        additional = verify_reply(reply, **args, latest=changed)
        self.assertEqual(additional["origins"], ["build", "qa"])
        # Unchanged verdict at QA in the review, but both local and shared
        # evidence changed later. Origins are relative to the review only.
        same_build = _REVIEWED.replace(
            "\nnode release ", 'lab:2 - lab:1 "Expired"\n\nnode release '
        )
        self.assertEqual(verify_reply(reply, **args, latest=same_build)["origins"], ["qa"])

    def test_reject_forks_even_on_unrelated_branches_and_identical_receipts(self):
        reply = issue_reply(**_PAIR)
        fork = _LATEST.replace("Typo in a draft", "New note")
        self.assertEqual(
            capture_network(fork)["nodes"]["qa"], capture_network(_LATEST)["nodes"]["qa"]
        )
        trace_network(_BEFORE, fork)  # A shared baseline alone would allow this.
        for latest in (_BEFORE, fork, _LATEST.replace("Run 29", "Run 25")):
            with self.assertRaisesRegex(WireError, "prefix"):
                verify_reply(reply, **_PAIR, latest=latest)
        for latest in (
            _LATEST.replace("ci.42", "ci.41"),
            _LATEST.replace("parcel.42", "parcel.43"),
        ):
            with self.assertRaises(WireError):
                verify_reply(reply, **_PAIR, latest=latest)
        with self.assertRaisesRegex(WireError, "prefix"):
            issue_reply(_REVIEWED, _BEFORE, "qa", request="x")

    def test_independent_latest_pin_detects_unannounced_update(self):
        reply = issue_reply(**_PAIR)
        late_pin = capture_network(_LATEST)["fingerprint"]
        self.assertTrue(verify_reply(reply, **_PAIR, latest=_REVIEWED)["current"])
        with self.assertRaisesRegex(WireError, "checkpoint"):
            verify_reply(reply, **_PAIR, latest=_REVIEWED, expected_latest=late_pin)
        self.assertFalse(verify_reply(reply, **_TRIPLE, expected_latest=late_pin)["current"])
        for pin in ("", False, late_pin.upper(), late_pin):
            with self.assertRaisesRegex(WireError, "checkpoint"):
                verify_reply(reply, **_TRIPLE, expected_latest=pin, unavailable=["docs"])

    def test_malformed_input_and_wrong_request_context(self):
        reply = issue_reply(**_PAIR)
        for bad in (True, "1qa", "qa.1", "", None, {}, ["q"], "q" * 49, "q\n", "Q", "é"):
            with self.assertRaises(WireError):
                issue_reply(**dict(_PAIR, request=bad))
        for node in ("x", False, [], None):
            with self.assertRaises(WireError):
                issue_reply(**dict(_PAIR, node=node))
        for k, v in (
            ("request", "different"),
            ("node", "release"),
            ("before", _REVIEWED),
            ("reviewed", _LATEST),
        ):
            with self.assertRaises(WireError):
                verify_reply(reply, **dict(_TRIPLE, **{k: v}))
        for key in reply:
            for value in (None, True, [], {}, reply[key] + "x"):
                with self.assertRaises(WireError):
                    verify_reply(reply | {key: value}, **_TRIPLE)
            with self.assertRaises(WireError):
                verify_reply({k: v for k, v in reply.items() if k != key}, **_TRIPLE)

    def test_transport_requires_exact_canonical_fields_and_at_most_one_lf(self):
        node = "d" * 48
        doc = _BASE.replace("node desk", "node " + node)
        pair = dict(node=node, before=doc, reviewed=doc, request="r" * 48)
        reply = issue_reply(**pair)
        wire = canonical(reply)
        self.assertLess(len(wire), MAX_REPLY)
        for data in (
            wire,
            wire + "\n",
            wire.encode(),
            (wire + "\n").encode(),
            dict(reversed(reply.items())),
        ):
            self.assertTrue(verify_reply(data, **pair, latest=doc)["current"])
        for bad in (
            reply | {"extra": ""},
            [],
            None,
            True,
            b"\xff",
            b"\xef\xbb\xbf" + wire.encode(),
            " " + wire,
            wire + "\r\n",
            wire + "\n\n",
            json.dumps(reply),
            '{"action":"keep",' + wire[1:],
            wire * 3,
        ):
            with self.assertRaises(WireError):
                verify_reply(bad, **pair, latest=doc)


class ReplyCliTest(unittest.TestCase):
    def command(self, *argv, data=b"", code=0):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", *argv],
            input=data,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        if code == 2:
            self.assertEqual(run.stdout, b"")
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertTrue(run.stderr)
        else:
            self.assertFalse(run.stderr)
        return run.stdout

    def test_roundtrip_and_exit_codes(self):
        req = ["qa", "--request", "review-42"]
        flags = ["verify-reply", "-", *req, "--before", _A, "--reviewed", _B, "--latest"]
        wire = self.command("reply", _A, _B, *req)
        self.assertEqual(wire, (canonical(issue_reply(**_PAIR)) + "\n").encode())
        self.assertTrue(json.loads(self.command(*flags, _B, data=wire))["current"])
        pin = capture_network(_LATEST)["fingerprint"]
        stale = self.command(*flags, _C, "--expect-latest", pin, data=wire, code=1)
        self.assertEqual(json.loads(stale), verify_reply(wire, **_TRIPLE))
        self.command(*flags, _B, "--expect-latest", pin, data=wire, code=2)
        shown = self.command(*flags, _C, "--unavailable", "build", data=wire, code=1)
        self.assertEqual(json.loads(shown)["state"], "blocked")
        other = self.command("reply", _A, _B, *req, "--unavailable", "docs")
        self.command(*flags, _C, data=other, code=2)
        self.command(*flags, _B, "--reviewed-unavailable", "docs", data=other)

    def test_wire_bytes_ignore_terminal_text_encoding(self):
        for args, expected in (
            (["reply", _A, _B, "qa", "--request", "review-42"], issue_reply(**_PAIR)),
            (["trace", _A, _B], trace_network(_BEFORE, _REVIEWED)),
        ):
            out = subprocess.check_output(
                [sys.executable, "-m", "premisewire", *args],
                env=dict(os.environ, PYTHONIOENCODING="utf-8-sig"),
                timeout=10,
            )
            self.assertEqual(out, canonical(expected).encode() + b"\n")

    def test_invalid_inputs_no_action(self):
        args = ["qa", "--request", "review-42"]
        self.command("reply", _A, _B, *args, "--unavailable", "build", code=2)
        self.command("reply", "-", "-", *args, code=2)
        flags = ["verify-reply", "-", *args, "--before", _A, "--reviewed", _B, "--latest"]
        self.command(*flags, "-", code=2)
        for data in (b"\xff", b"{}", b"x" * (MAX_REPLY + 1)):
            self.command(*flags, _B, data=data, code=2)
