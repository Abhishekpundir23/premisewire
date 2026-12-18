import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from examples.exchange_pipe import _peer
from examples.outbox_pipe import run
from examples.review_tool_demo import _change
from premisewire import canonical
from premisewire.cli import main
from premisewire.review_exchange import MAX_MESSAGE, ReviewExchange, withdraw_exchange_offer


class OutboxCLI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes, _, self.issue = _peer(self.root / "build")
        self.sender = [self.host["database"], "--sender", "build"]

    def call(self, *args, data=b"", error=False):
        out, err = io.BytesIO(), io.StringIO()
        with (
            patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data))),
            patch.object(sys, "stdout", SimpleNamespace(buffer=out)),
            redirect_stderr(err),
        ):
            try:
                code = main(["outbox", *map(str, args)])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, 2 if error else 0, err.getvalue())
        if error:
            self.assertEqual(out.getvalue(), b"")
            self.assertTrue(err.getvalue())
            return None
        self.assertFalse(err.getvalue())
        value = json.loads(out.getvalue())
        self.assertEqual(out.getvalue(), (canonical(value) + "\n").encode())
        return value

    def test_issue_both_encodings_and_page_after_publication(self):
        one = self.call("issue", *self.issue)
        two = self.issue.copy()
        two[two.index("--request") + 1] = "report-8"
        artifact = self.call("issue", *two, "--encoding", "a2a")
        self.assertEqual(self.call("pending", *self.sender), [])
        _change("publish", self.host, self.notes)
        self.host["feed"].unlink()
        first, second = self.call("pending", *self.sender)
        self.assertEqual(first["notice"], withdraw_exchange_offer(one))
        self.assertEqual(second["notice"], withdraw_exchange_offer(artifact, encoding="a2a"))
        self.assertEqual(self.call("pending", *self.sender, "--limit", 1), [first])
        self.assertEqual(self.call("pending", *self.sender, "--after", first["sequence"]), [second])
        self.assertEqual(self.call("pending", *self.sender, "--after", second["sequence"]), [])

    def test_withdrawal_uses_authenticated_peer_and_bounded_original_bytes(self):
        self.call("issue", *self.issue)
        _change("revoke", self.host, self.notes)
        (item,) = self.call("pending", *self.sender)
        target, _, _, _ = _peer(self.root / "desk")
        desk = ReviewExchange(
            target["database"],
            sender="build",
            recipient="desk",
            task="job-7",
            reviewer="mira",
            case_id="reviewtool",
        )
        reply = desk.withdraw("report-7", item["notice"])
        raw = canonical(reply).encode()
        ack = ["acknowledge", *self.sender, "--sequence", item["sequence"]]
        stdin = [*ack, "--receipt", "-", "--recipient"]
        self.call(*stdin, "other", data=raw, error=True)
        duplicate = b'{"id":"' + reply["id"].encode() + b'",' + raw[1:]
        for message in (b"", b"{}", duplicate, raw.ljust(MAX_MESSAGE + 1)):
            self.call(*stdin, "desk", data=message, error=True)
        self.assertEqual(self.call("pending", *self.sender), [item])
        self.assertIs(self.call(*stdin, "desk", data=raw.ljust(MAX_MESSAGE)), True)
        self.assertEqual(self.call("pending", *self.sender), [])
        path = self.root / "ack"
        path.write_bytes(raw)
        self.assertIs(self.call(*ack, "--recipient", "desk", "--receipt", path), False)
        self.call(*stdin, "desk", data=b"{}", error=True)

    def test_refuse_untrusted_or_oversized_selection_and_repeated_route(self):
        self.call("issue", *self.issue, "--recipient", "desk", error=True)
        self.call("issue", *self.issue, "--enc", "json", error=True)
        for key in ("slots", "feed", "packets", "pending"):
            args = self.issue.copy()
            args[args.index("--" + key) + 1] = "-"
            self.call("issue", *args, data=b"[]", error=True)
        slots = self.issue[self.issue.index("--slots") + 1]
        slots.write_bytes(slots.read_bytes().ljust(65537))
        self.call("issue", *self.issue, error=True)
        _change("revoke", self.host, self.notes)
        self.assertEqual(self.call("pending", *self.sender), [])

    def test_reject_ambiguous_or_invalid_pagination(self):
        for extra in (
            ("--limit", 0),
            ("--limit", 101),
            ("--limit", 1, "--limit", 2),
            ("--after", -1),
            ("--after", 2**53),
            ("--after", 0, "--after", 1),
            ("--sender", "build"),
        ):
            self.call("pending", *self.sender, *extra, error=True)

    @unittest.skipUnless(os.name == "posix", "local CLI pipes")
    def test_two_peers_lost_ack_and_inflight_read_across_processes(self):
        self.assertEqual(
            run(),
            dict(
                withdrawal_attempts=["east", "west", "east"],
                interrupted_read_withheld=True,
                remaining=[],
                receipts_preserved=True,
            ),
        )
