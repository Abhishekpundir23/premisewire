"""Check the host boundary and the live effects of desk updates on MCP results."""

import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_updates_demo import _history, _notes
from premisewire import WireError, canonical
from premisewire import review_tool as tool
from premisewire.mcp import _Server
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
ERROR = {
    "isError": True,
    "content": [
        {"type": "text", "text": "Review unavailable. Ask the host to refresh the review."}
    ],
}


def request(method="tools/call", **params):
    return dict(jsonrpc="2.0", id=5, method=method, params=dict(_meta=META, **params))


class ReviewTool(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())) / "private #é%"
        root.mkdir()
        self.database = root / "local.db"
        self.paths = dict(
            database=self.database,
            feed=root / "evidence.json",
            pending=root / "host.json",
            packets=root / "causes.json",
        )
        TrackedTurnStore.create(self.database)
        self.desk = ReviewDesk(self.database)
        self.feed = self.publish(5)
        self.host = dict(case_id="desk", expected=self.feed["digest"])
        self.notes = [dict(n, version=1) for n in _notes(_history())]
        self.paths["feed"].write_text(canonical(self.feed))
        self.setup_queue(self.notes)

    def publish(self, revision):
        feed = build_feed(case_id="desk", samples=_history()[:revision])
        RunObserver(self.database).apply(feed, case_id="desk", expected=feed["digest"])
        return feed

    def prepare(self, reviewer, notes):
        prepared = self.desk.prepare(self.feed, **self.host, reviewer=reviewer, notes=notes)
        return [dict(reviewer=reviewer, id=r["id"], ticket=r["ticket"]) for r in prepared]

    def setup_queue(self, notes):
        self.pending = self.prepare("mira", notes)
        self.rows = self.desk.explain_pending_reviews(self.feed, **self.host, pending=self.pending)
        self.paths["pending"].write_text(canonical(self.pending))
        self.paths["packets"].write_text(canonical(self.rows) + "\n")
        self.server = self.start()

    def start(self, **options):
        return _Server(
            tool._ReviewTool(**(self.paths | self.host | dict(reviewer="mira") | options))
        )

    def call(self, **args):
        result = self.server.handle(request(name="get_review_cause", arguments=args))["result"]
        if result["isError"]:
            self.assertEqual(result["content"], ERROR["content"])
            self.assertNotIn("structuredContent", result)
            return None
        record = result["structuredContent"]
        self.assertEqual(record, json.loads(result["content"][0]["text"]))
        return record

    def confirm_last(self):
        last = self.pending[-1]
        self.desk.confirm(
            case_id="desk", reviewer="mira", shown=[dict(id=last["id"], ticket=last["ticket"])]
        )

    def test_private_discovery_and_minimal_result_from_first_transition(self):
        result = self.server.handle(request("tools/list"))["result"]
        self.assertEqual((result["ttlMs"], result["cacheScope"]), (0, "private"))
        (entry,) = result["tools"]
        self.assertEqual(entry["name"], "get_review_cause")
        self.assertTrue(entry["annotations"]["readOnlyHint"])
        self.assertEqual(entry["inputSchema"]["required"], ["id"])
        self.assertFalse(entry["inputSchema"]["additionalProperties"])
        self.assertEqual(set(entry["outputSchema"]["required"]), {"id", "attention", "cause"})
        for value in ["brief", "handoff", "mira", "desk", self.host["expected"]]:
            self.assertNotIn(value, canonical(result))
        for note, fields in (
            ("brief", {"status": ["supported", "refuted"]}),
            ("receipt", {"receipt_current": [True, False]}),
        ):
            record = dict(
                id=note, attention="new", cause=dict(kind="change", revision=2, fields=fields)
            )
            self.assertEqual(self.call(id=note), record)
            self.assertEqual(self.call(id=note), record)
        for name in ("confirm", "confirm-display", "publish", "prepare", "release", "get_brief"):
            self.assertEqual(self.server.handle(request(name=name))["error"]["code"], -32602)

    def test_bad_arguments_and_extra_authority_never_open_data(self):
        with patch.object(tool, "_read", side_effect=AssertionError):
            for args in (
                {},
                dict(id=None),
                dict(id=1),
                dict(id=["brief"]),
                dict(id="unknown"),
                dict(id="brief\n"),
                dict(id="brief", reviewer="mira"),
                dict(id="brief", grant="both"),
                dict(id="brief", database="mine"),
                dict(id="brief", seen=None),
                dict(id="brief", ticket=self.pending[0]["ticket"]),
            ):
                self.assertIsNone(self.call(**args))

    def test_read_only_snapshots_and_no_implicit_confirmation(self):
        original = self.database.read_bytes()
        with patch("sqlite3.connect", wraps=sqlite3.connect) as connect:
            self.assertTrue(self.call(id="brief"))
            self.assertEqual(connect.call_count, 2)
            for args, kwargs in connect.call_args_list:
                self.assertTrue(kwargs["uri"])
                self.assertTrue(args[0].endswith("?mode=ro"))
        self.assertEqual(original, self.database.read_bytes())
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(
                db.execute("SELECT sum(confirmed) FROM review_displays").fetchone(), (0,)
            )

    def test_another_reviewer_with_same_ids_cannot_rebind_a_running_tool(self):
        other = self.prepare("jo", [dict(n, grant="none") for n in self.notes])
        self.paths["pending"].write_text(canonical(other))
        with self.assertRaises(WireError):
            self.start()
        self.assertEqual(self.call(id="brief")["cause"]["kind"], "change")
        rows = self.desk.explain_pending_reviews(self.feed, **self.host, pending=other)
        self.paths["packets"].write_text(canonical(rows))
        self.assertIsNone(self.call(id="brief"))
        self.server = self.start(reviewer="jo")
        self.assertEqual(self.call(id="brief")["cause"], {"kind": "withheld"})

    def test_mixed_queue_is_rejected_even_when_all_tickets_and_packets_are_valid(self):
        pending = [self.pending[0], *self.prepare("dev", self.notes[1:])]
        rows = self.desk.explain_pending_reviews(self.feed, **self.host, pending=pending)
        self.paths["pending"].write_text(canonical(pending))
        self.paths["packets"].write_text(canonical(rows))
        with self.assertRaises(WireError):
            self.start()

    def test_no_partial_answer_for_late_damage_or_removed_files(self):
        for name in ("feed", "packets", "database"):
            path = self.paths[name]
            data = path.read_bytes()
            path.unlink()
            self.assertIsNone(self.call(id="brief"))
            self.assertFalse(path.exists())
            path.write_bytes(data)
            self.assertTrue(self.call(id="brief"))
        self.rows[-1]["cause"] = None
        self.paths["packets"].write_text(canonical(self.rows))
        self.assertIsNone(self.call(id="brief"))
        with self.assertRaises(WireError):
            self.start()

    def test_wholly_held_queue_never_opens_feed_but_still_checks_the_head(self):
        self.paths["feed"].unlink()
        self.setup_queue([dict(note, grant="none", version=2) for note in self.notes])
        self.assertEqual(
            self.call(id="brief"), dict(id="brief", attention="new", cause=dict(kind="withheld"))
        )
        self.publish(6)
        self.assertIsNone(self.call(id="brief"))

    def test_revocation_after_startup_blocks_read_before_loading_the_feed(self):
        self.prepare("mira", [dict(self.notes[-1], grant="none", version=2)])
        with patch.object(tool, "_read", side_effect=AssertionError):
            self.assertIsNone(self.call(id="brief"))

    def test_confirmation_of_a_different_ticket_during_read_invalidates_the_answer(self):
        read = tool._read
        calls = []

        def interleave(path, limit):
            calls.append(path)
            if path == self.paths["feed"]:
                self.confirm_last()
            return read(path, limit)

        with patch.object(tool, "_read", interleave):
            self.assertIsNone(self.call(id="brief"))
        self.assertEqual(calls, [self.paths["packets"], self.paths["feed"]])
        self.assertIsNone(self.call(id="brief"))

    def test_reject_nonfiles_duplicates_and_oversize_data(self):
        for name in self.paths:
            with self.assertRaisesRegex(WireError, "stdin"):
                self.start(**{name: "-"})
        for name, limit in (
            ("pending", 4096 * 256),
            ("packets", 1024 * 256),
            ("feed", 8 * 1024**2),
        ):
            path = self.paths[name]
            data = path.read_bytes()
            path.write_bytes(b" " * (limit + 1))
            with self.assertRaisesRegex(WireError, "too large"):
                self.start()
            path.write_bytes(data)
        for raw in ("{}", "null", '[{"reviewer":"jo","reviewer":"mira"}]', "[]", "[false]"):
            self.paths["pending"].write_text(raw)
            with self.assertRaises(WireError):
                self.start()

    def test_stdio_recovery_and_startup_errors(self):
        cmd = [
            sys.executable,
            "-m",
            "premisewire",
            "observer",
            "mcp",
            self.paths["feed"],
            "--database",
            self.database,
            "--pending",
            self.paths["pending"],
            "--packets",
            self.paths["packets"],
            "--case",
            "desk",
            "--expected",
            self.host["expected"],
            "--reviewer",
            "mira",
        ]
        call = canonical(request(name="get_review_cause", arguments=dict(id="brief")))
        duplicate = call.replace('"id":"brief"', '"id":"handoff","id":"brief"')
        lines = [" " * 65536, duplicate, call]
        proc = subprocess.run(
            cmd, input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=15
        )
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        long, bad, good = map(json.loads, proc.stdout.splitlines())
        self.assertEqual(long["error"]["code"], -32600)
        self.assertEqual(bad["error"]["code"], -32700)
        self.assertEqual(good["result"]["structuredContent"], self.call(id="brief"))
        for extra in (["--reviewer", "dev"], ["--pending", "-"], ["--grant", "both"], []):
            if not extra:
                self.confirm_last()
            proc = subprocess.run(
                cmd + extra, input=call + "\n", capture_output=True, text=True, timeout=15
            )
            self.assertEqual((proc.returncode, proc.stdout), (2, ""))
            self.assertNotIn("Traceback", proc.stderr)
            self.assertNotIn(self.pending[0]["ticket"], proc.stderr)
