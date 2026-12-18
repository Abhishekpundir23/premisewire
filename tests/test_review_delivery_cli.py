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

from examples.review_tool_demo import _change, _write_case
from premisewire import canonical
from premisewire.cli import main
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_refs import review_refs, review_values


@unittest.skipUnless(os.name == "posix", "local POSIX checkpoints")
class DeliveryCLI(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(root / "desk", "mira")
        slots = [dict(id="brief", field="status")]
        menu = review_refs(slots, **self.host)
        pin = save_review_draft(root / "draft", canonical(menu), menu)
        (root / "slots").write_text(canonical(slots), encoding="ascii")
        self.intent = [
            "--expected",
            self.host["expected"],
            "--digest",
            pin,
            "--slots",
            root / "slots",
        ]
        self.request = ["--request", "notification"]
        self.files = ["--checkpoint", root / "draft"]
        for key in ("feed", "pending", "packets"):
            self.files.extend(["--" + key, self.host[key]])
        self.values = review_values(slots, **self.host)

    def call(self, op, *args, data=b"", error=False):
        argv = [
            "delivery",
            op,
            self.host["database"],
            "--case",
            "reviewtool",
            "--reviewer",
            "mira",
            *args,
        ]
        out, err = io.BytesIO(), io.StringIO()
        with (
            patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data))),
            patch.object(sys, "stdout", SimpleNamespace(buffer=out)),
            redirect_stderr(err),
        ):
            try:
                code = main(list(map(str, argv)))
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

    def test_receipt_survives_confirm_and_missing_draft(self):
        item = self.call("enqueue", *self.request, *self.intent)
        self.assertEqual(self.call("outbox", "--limit", 1), [item])
        self.assertEqual(self.call("arrivals"), [])
        self.call("deliver", *self.request, *self.files)
        self.assertEqual(self.call("arrivals"), [dict(item, state="accepted")])
        self.assertEqual(self.call("read", *self.request, *self.files), self.values)
        _change("confirm", self.host, self.notes)
        self.call("read", *self.request, *self.files, error=True)
        self.files[1].unlink()
        receipt = self.call("receipt", *self.request)
        self.assertEqual(receipt, self.call("deliver", *self.request, *self.files))
        ack = [*self.request, "--receipt", "-"]
        self.call("acknowledge", *ack, data=b"{}", error=True)
        self.call("acknowledge", *ack, data=b" " * 1025, error=True)
        closed = self.call("acknowledge", *ack, data=canonical(receipt).encode())
        self.assertEqual(closed, dict(item, state="acknowledged"))
        self.assertEqual(self.call("outbox"), [])
        self.assertEqual(self.call("status", *self.request), closed)
        self.assertEqual(self.call("arrivals", "--after", "notification"), [])

    def test_refuse_ambiguous_route_and_retire_pending_work(self):
        self.call("enqueue", *self.request, *self.intent[:-1], "-", data=b"[]", error=True)
        self.call("enqueue", *self.request, *self.intent, "--reviewer", "jo", error=True)
        self.call("enqueue", *self.request, *self.intent, *self.request, error=True)
        self.call("outbox", "--limit", 0, error=True)
        self.call("outbox", "--lim", 1, error=True)
        self.assertEqual(self.call("outbox"), [])
        item = self.call("enqueue", *self.request, *self.intent)
        self.assertEqual(self.call("cancel", *self.request), dict(item, state="cancelled"))
        self.call("receipt", *self.request, error=True)
        self.call("deliver", *self.request, *self.files, error=True)
        self.assertEqual(self.call("arrivals"), [])
