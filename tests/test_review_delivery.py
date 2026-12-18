"""A local arrival records host intent, never permission to redisplay an answer."""

import json
import os
import sqlite3
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs, review_values


@unittest.skipUnless(os.name == "posix", "local POSIX checkpoints")
class Delivery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(self.root / "host", "mira")
        self.route = {k: self.host[k] for k in ("database", "case_id", "reviewer")}
        self.files = {k: self.host[k] for k in ("feed", "pending", "packets")}
        self.path = self.files["checkpoint"] = self.root / "proposal"
        self.slots = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
        self.refs = review_refs(self.slots, **self.host)
        self.digest = save_review_draft(self.path, canonical(self.refs), self.refs)
        self.inputs = dict(expected=self.host["expected"], digest=self.digest, slots=self.slots)
        self.desk = ReviewDelivery(**self.route)
        self.values = review_values(self.slots, **self.host)

    def enqueue(self, request="draft", **overrides):
        return self.desk.enqueue(request, **(self.inputs | overrides))

    def deliver(self, request="draft"):
        return self.desk.deliver(request, **self.files)

    def read(self, request="draft"):
        return self.desk.read(request, **self.files)

    def test_recover_intent_and_receipt_from_only_the_authority(self):
        self.assertEqual(self.desk.outbox(), [])
        self.assertEqual(self.desk.arrivals(), [])
        entry = self.enqueue()
        binding = [
            "premisewire/review-delivery/1",
            "draft",
            self.host["case_id"],
            "mira",
            self.host["expected"],
            self.digest,
            self.slots,
        ]
        pin = sha256(canonical(binding).encode()).hexdigest()
        self.assertEqual(entry, dict(request="draft", state="pending", id=pin))
        self.assertEqual(entry, self.enqueue())
        self.slots.reverse()
        current = ReviewDelivery(**self.route)
        self.assertEqual(current.outbox(), [entry])
        with self.assertRaises(WireError):
            self.read()
        with self.assertRaises(WireError):
            current.receipt("draft")
        guess = dict(request="draft", id=pin, format="premisewire/review-arrival/1")
        with self.assertRaises(WireError):
            current.acknowledge("draft", guess)
        self.assertEqual(current.deliver("draft", **self.files), guess)
        self.assertEqual(self.desk.outbox(), [dict(entry, state="accepted")])
        self.assertEqual(self.desk.outbox(), self.desk.arrivals())
        self.assertEqual(self.read(), self.values)
        closed = self.desk.acknowledge("draft", guess)
        self.assertEqual(closed, dict(entry, state="acknowledged"))
        self.assertEqual(current.acknowledge("draft", guess), closed)
        self.assertEqual(current.receipt("draft"), guess)
        self.assertEqual(self.deliver(), guess)
        self.assertEqual(current.outbox(), [])
        self.assertEqual(current.arrivals(), [closed])
        self.assertIs(self.read()[1]["after"], False)

    def test_no_checkpoint_or_private_tickets_in_delivery_record(self):
        self.enqueue()
        receipt = self.deliver()
        with closing(sqlite3.connect(self.route["database"])) as db:
            db.row_factory = sqlite3.Row
            row = dict(db.execute("SELECT * FROM review_deliveries").fetchone())
        self.assertEqual(
            set(row),
            {"request", "case_id", "reviewer", "expected", "digest", "slots", "binding", "state"},
        )
        self.assertEqual(row["slots"], canonical(self.slots))
        self.assertEqual(set(receipt), {"id", "format", "request"})
        stored = canonical([row, receipt])
        tickets = json.loads(self.files["pending"].read_bytes())
        for secret in [
            *self.refs,
            *(t["ticket"] for t in tickets),
            "supported",
            "false",
            str(self.root),
        ]:
            self.assertNotIn(secret, stored)

    def test_first_commit_needs_live_evidence_but_lost_ack_does_not(self):
        self.enqueue("arrived")
        self.enqueue("waiting")
        first = self.deliver("arrived")
        _change("revoke", self.host, self.notes)
        with self.assertRaises(WireError):
            self.read("arrived")
        with self.assertRaises(WireError):
            self.deliver("waiting")
        self.assertEqual(self.desk.status("waiting")["state"], "pending")
        for path in self.files.values():
            path.unlink()
        self.assertEqual(self.deliver("arrived"), first)
        self.assertEqual(self.desk.receipt("arrived"), first)
        self.assertEqual(self.desk.acknowledge("arrived", first)["state"], "acknowledged")
        with self.assertRaises(WireError):
            self.read("arrived")
        self.assertEqual(self.desk.cancel("waiting")["state"], "cancelled")

    def test_idempotent_replay_cannot_redirect_an_intent(self):
        entry = self.enqueue()
        for fields in (
            dict(slots=self.slots[::-1]),
            dict(digest="f" * 64),
            dict(expected="a" * 64),
        ):
            with self.assertRaises(WireError):
                self.enqueue(**fields)
        for update in (dict(reviewer="jo"), dict(case_id="sibling")):
            other = ReviewDelivery(**(self.route | update))
            self.assertEqual(other.outbox(), [])
            with self.assertRaises(WireError):
                other.enqueue("draft", **self.inputs)
            with self.assertRaises(WireError):
                other.deliver("draft", **self.files)
            with self.assertRaises(WireError):
                other.cancel("draft")
        self.assertEqual(self.desk.status("draft"), entry)
        self.deliver()
        other = ReviewDelivery(**(self.route | dict(reviewer="jo")))
        self.assertFalse(other.arrivals())
        with self.assertRaises(WireError):
            other.read("draft", **self.files)
        with self.assertRaises(WireError):
            other.receipt("draft")

    def test_wrong_ack_never_empties_the_outbox(self):
        self.enqueue()
        self.enqueue("other")
        first, second = self.deliver(), self.deliver("other")
        for bad in (
            None,
            {},
            second,
            dict(first, id=second["id"]),
            dict(first, request="other"),
            dict(first, format="premisewire/notice-ack/1"),
            dict(first, extra=False),
        ):
            with self.assertRaises(WireError):
                self.desk.acknowledge("draft", bad)
        self.assertEqual(len(self.desk.outbox()), 2)
        with self.assertRaises(WireError):
            self.desk.cancel("draft")
        self.desk.acknowledge("draft", first)
        with self.assertRaises(WireError):
            self.desk.acknowledge("draft", second)
        with self.assertRaises(WireError):
            self.desk.cancel("draft")
        self.assertEqual([r["request"] for r in self.desk.outbox()], ["other"])

    def test_cancellation_is_permanent_and_cannot_create_a_receipt(self):
        entry = self.enqueue()
        for _ in range(2):
            self.assertEqual(self.desk.cancel("draft"), dict(entry, state="cancelled"))
            self.assertEqual(self.enqueue()["state"], "cancelled")
            with self.assertRaises(WireError):
                self.deliver()
            with self.assertRaises(WireError):
                self.read()
            with self.assertRaises(WireError):
                self.desk.receipt("draft")
        self.assertEqual(self.desk.outbox(), [])
        self.assertEqual(self.desk.arrivals(), [])

    def test_bounded_pages_distinguish_arrivals_from_obligations(self):
        for key in ("c", "a", "b", "z"):
            self.enqueue(key)
        self.desk.cancel("z")
        self.desk.acknowledge("c", self.deliver("c"))
        self.deliver("b")
        self.assertEqual([x["request"] for x in self.desk.outbox()], ["a", "b"])
        self.assertEqual([x["request"] for x in self.desk.arrivals()], ["b", "c"])
        page = self.desk.outbox(limit=1)
        self.assertEqual([x["request"] for x in page], ["a"])
        self.assertEqual(
            self.desk.outbox(after=page[0]["request"], limit=1), self.desk.arrivals(limit=1)
        )
        self.assertFalse(self.desk.arrivals(after="c"))
        for bad in (0, True, 257, 1.5):
            with self.assertRaises(WireError):
                self.desk.arrivals(limit=bad)
        with self.assertRaises(WireError):
            self.desk.outbox(after="")

    def test_changed_file_or_correct_digest_for_wrong_order_cannot_deliver(self):
        self.enqueue()
        saved = self.path.read_bytes()
        self.path.write_text(canonical(self.refs[::-1]))
        self.enqueue("reversed", digest=sha256(self.path.read_bytes()).hexdigest())
        for key in ("draft", "reversed"):
            with self.assertRaises(WireError):
                self.deliver(key)
        self.path.unlink()
        with self.assertRaises(WireError):
            self.deliver()
        self.path.write_bytes(saved)
        self.assertEqual(self.deliver(), self.desk.receipt("draft"))
        self.assertEqual(len(self.desk.arrivals()), 1)

    def test_republication_rejects_first_use_but_keeps_pending_intent(self):
        entry = self.enqueue()
        _change("publish", self.host, self.notes)
        with self.assertRaises(WireError):
            self.deliver()
        self.assertEqual(self.enqueue(), entry)
        with self.assertRaises(WireError):
            self.enqueue("new")
        self.assertEqual(self.desk.outbox(), [entry])

    def test_recheck_during_read_and_acknowledgement_race(self):
        from premisewire import review_delivery

        self.enqueue()
        receipt = self.deliver()
        original = review_delivery._resume

        def after_read(*args, **kwargs):
            value = original(*args, **kwargs)
            self.desk.acknowledge("draft", receipt)
            return value

        with patch.object(review_delivery, "_resume", after_read):
            self.assertEqual(self.read(), self.values)

        def withdraw(*args, **kwargs):
            value = original(*args, **kwargs)
            _change("confirm", self.host, self.notes)
            return value

        with patch.object(review_delivery, "_resume", withdraw), self.assertRaises(WireError):
            self.read()
        self.assertEqual(self.desk.receipt("draft"), receipt)

    def test_another_worker_accepts_before_revocation_during_validation(self):
        self.enqueue()
        other = ReviewDelivery(**self.route)
        resolve = self.desk._resolve

        def accept_then_revoke(*args):
            other.deliver("draft", **self.files)
            _change("revoke", self.host, self.notes)
            return resolve(*args)

        with patch.object(self.desk, "_resolve", accept_then_revoke):
            recovered = self.deliver()
        self.assertEqual(recovered, other.receipt("draft"))
        self.assertEqual(len(self.desk.arrivals()), 1)
        with self.assertRaises(WireError):
            self.read()

    def test_unreadable_selection_column_is_an_unavailable_delivery(self):
        self.enqueue()
        self.deliver()
        with closing(sqlite3.connect(self.route["database"])) as db:
            db.execute("ALTER TABLE review_deliveries RENAME COLUMN slots TO previous_slots")
        with self.assertRaises(WireError):
            self.desk.receipt("draft")
        with self.assertRaises(WireError):
            self.desk.arrivals()

    def test_inconsistent_saved_binding_fails_closed(self):
        self.enqueue()
        self.deliver()
        with closing(sqlite3.connect(self.route["database"])) as db, db:
            db.execute("UPDATE review_deliveries SET slots=?", (canonical(self.slots[::-1]),))
        for check in (
            self.read,
            self.deliver,
            self.desk.arrivals,
            lambda: self.desk.receipt("draft"),
        ):
            with self.assertRaises(WireError):
                check()

    def test_malformed_routes_and_impossible_selections(self):
        for bad in ("", "INVALID", "a" * 49, None, 7):
            with self.assertRaises(WireError):
                self.enqueue(bad)
        oversized = [dict(id=f"n{i}", field="status") for i in range(257)]
        for bad in (
            dict(slots=[]),
            dict(slots=self.slots * 2),
            dict(slots=oversized),
            dict(slots=[dict(self.slots[0], recipient="jo")]),
            dict(expected=None),
            dict(digest=self.digest.upper()),
        ):
            with self.assertRaises(WireError):
                self.enqueue(**bad)
        self.assertFalse(self.desk.outbox())
        self.assertFalse(self.desk.arrivals())
