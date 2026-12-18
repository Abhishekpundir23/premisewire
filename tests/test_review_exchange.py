"""Two independent authorities with the same history and different local tickets."""

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_exchange import (
    ReviewExchange,
    verify_exchange_receipt,
    withdraw_exchange_offer,
)
from premisewire.review_refs import review_values

ROUTE = dict(case_id="reviewtool", reviewer="mira", sender="build", recipient="desk", task="task-2")
SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.a, self.notes = _write_case(self.root / "a", "mira")
        self.b, self.others = _write_case(self.root / "b", "mira")
        self.source = ReviewExchange(self.a["database"], **ROUTE)
        self.dest = ReviewExchange(self.b["database"], **ROUTE)
        self.left, self.right = [
            dict(
                slots=SLOTS.copy(),
                **{k: row[k] for k in ("feed", "pending", "packets", "expected")},
            )
            for row in (self.a, self.b)
        ]
        self.expected = review_values(SLOTS, **self.b)
        self.offer = self.source.offer("r", **self.left)
        self.artifact = self.source.offer("r", encoding="a2a", **self.left)
        self.probes = []

    def confirm(self, probe):
        self.probes.append(probe.copy())
        return self.source.confirm("r", canonical(probe).encode(), **self.left)

    def accept(self, **changes):
        return self.dest.accept(
            "r", self.offer, **(dict(confirm=self.confirm, **self.right) | changes)
        )

    def read(self, **changes):
        return self.dest.read("r", **(dict(confirm=self.confirm, **self.right) | changes))

    def test_independent_desks_recover_one_receipt_across_both_encodings(self):
        self.assertNotEqual(self.a["pending"].read_bytes(), self.b["pending"].read_bytes())
        self.assertEqual(self.offer.keys(), {"format", "id"})
        self.assertEqual(self.offer["format"], "premisewire/review-offer/1")
        self.assertEqual(
            self.artifact,
            dict(
                artifactId=self.offer["id"],
                parts=[dict(mediaType="application/json", data=self.offer)],
            ),
        )
        with self.assertRaises(WireError):
            self.read()
        receipt = self.dest.accept(
            "r",
            json.dumps(self.artifact, indent=2).encode(),
            encoding="a2a",
            confirm=self.confirm,
            **self.right,
        )
        self.assertEqual(receipt, dict(format="premisewire/review-received/1", id=self.offer["id"]))
        self.assertTrue(verify_exchange_receipt(self.offer, canonical(receipt)))
        self.assertTrue(verify_exchange_receipt(self.artifact, receipt, encoding="a2a"))
        self.assertEqual(self.accept(confirm=None), receipt)
        self.assertEqual(self.read(), self.expected)
        self.assertIs(self.read()[1]["after"], False)
        self.assertEqual(len({p["nonce"] for p in self.probes}), 3)
        self.assertEqual(ReviewExchange(self.b["database"], **ROUTE).receipt("r"), receipt)
        with closing(sqlite3.connect(self.b["database"])) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM review_exchanges").fetchone()[0], 1)

    def test_changes_on_source_or_recipient_withhold_all_cells(self):
        receipt = self.accept()
        _change("revoke", self.a, self.notes)
        with self.assertRaises(WireError):
            self.read()
        _change("publish", self.b, self.others)
        self.b["feed"].unlink()
        self.assertEqual(self.accept(confirm=None), receipt)
        with self.assertRaises(WireError):
            self.read()

    def test_replay_of_confirmation_or_mutated_probe_fails(self):
        saved = []

        def fresh(probe):
            saved.append(self.confirm(probe))
            return saved[0]

        self.accept(confirm=fresh)
        with self.assertRaises(WireError):
            self.read(confirm=lambda probe: saved[0])

        def switch(probe):
            probe.update(nonce="0" * 64)
            return self.confirm(probe)

        with self.assertRaises(WireError):
            self.read(confirm=switch)
        self.assertEqual(self.read(), self.expected)

    def test_recipient_change_inside_confirmation_prevents_commit(self):
        def confirm(probe):
            response = self.confirm(probe)
            _change("confirm", self.b, self.others)
            return response

        with self.assertRaises(WireError):
            self.accept(confirm=confirm)
        with self.assertRaises(WireError):
            self.dest.receipt("r")

    def test_receiver_selects_route_task_and_slots(self):
        for changes in (dict(task="other"), dict(recipient="other"), dict(sender="other")):
            other = ReviewExchange(self.b["database"], **(ROUTE | changes))
            with self.assertRaises(WireError):
                other.accept("r", self.offer, confirm=self.confirm, **self.right)
        with self.assertRaises(WireError):
            self.accept(slots=SLOTS[::-1])
        with self.assertRaises(WireError):
            self.dest.accept("alternative", self.offer, confirm=self.confirm, **self.right)
        with self.assertRaises(WireError):
            self.dest.receipt("r")
        self.accept()
        with self.assertRaises(WireError):
            other.receipt("r")
        with self.assertRaises(WireError):
            other.accept("r", self.offer, confirm=self.confirm, **self.right)
        with self.assertRaises(WireError):
            self.read(slots=SLOTS[:1])
        with self.assertRaises(WireError):
            self.dest.accept("r", dict(self.offer, id="0" * 64), confirm=self.confirm, **self.right)

    def test_withdrawal_survives_restart_and_precedes_offer(self):
        notice = withdraw_exchange_offer(self.artifact, encoding="a2a")
        self.assertEqual(notice, withdraw_exchange_offer(self.offer))
        ack = self.dest.withdraw("r", canonical(notice).encode())
        self.assertEqual(ack["format"], "premisewire/review-withdrawn/1")
        self.assertNotEqual(ack["id"], self.offer["id"])
        self.assertTrue(
            self.source.verify_withdrawal("r", self.artifact, canonical(ack), encoding="a2a")
        )
        self.dest = ReviewExchange(self.b["database"], **ROUTE)
        self.assertEqual(ack, self.dest.withdraw("r", notice))
        with self.assertRaises(WireError):
            self.accept()
        with self.assertRaises(WireError):
            self.dest.receipt("r")
        with self.assertRaises(WireError):
            verify_exchange_receipt(self.offer, ack)
        self.assertEqual(self.probes, [])
        with closing(sqlite3.connect(self.b["database"])) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM review_withdrawals").fetchone()[0], 1)

    def test_withdrawal_is_scoped_to_one_route_request_and_offer(self):
        notice = withdraw_exchange_offer(self.offer)
        self.dest.withdraw("r", dict(notice, id="0" * 64))
        other = ReviewExchange(self.b["database"], **dict(ROUTE, task="other"))
        for bad in (
            other.withdraw("r", notice),
            self.dest.withdraw("other", notice),
            self.dest.withdraw("r", dict(notice, id="1" * 64)),
            notice,
        ):
            with self.assertRaises(WireError):
                self.source.verify_withdrawal("r", self.offer, bad)
        receipt = self.accept()
        self.assertEqual(self.read(), self.expected)
        self.dest.withdraw("r", notice)
        self.assertEqual(self.dest.receipt("r"), receipt)
        self.assertEqual(self.accept(confirm=None), receipt)
        with self.assertRaises(WireError):
            self.read()
        self.assertEqual(len(self.probes), 2)

    def confirm_then_withdraw(self, probe):
        answer = self.confirm(probe)
        restarted = ReviewExchange(self.b["database"], **ROUTE)
        restarted.withdraw("r", withdraw_exchange_offer(self.offer))
        return answer

    def test_early_withdrawal_overtakes_confirmation_before_arrival(self):
        with self.assertRaises(WireError):
            self.accept(confirm=self.confirm_then_withdraw)
        with self.assertRaises(WireError):
            self.dest.receipt("r")

    def test_early_withdrawal_overtakes_confirmation_before_read(self):
        receipt = self.accept()
        with self.assertRaises(WireError):
            self.read(confirm=self.confirm_then_withdraw)
        self.assertEqual(self.dest.receipt("r"), receipt)

    def test_pending_confirmation_does_not_see_uncommunicated_source_changes(self):
        # The strongest claim is a checked snapshot. A correction after replying
        # can happen before the confirmation reaches the recipient.
        receipt = self.accept()

        def late(probe):
            answer = self.confirm(probe)
            _change("revoke", self.a, self.notes)
            return answer

        self.assertEqual(self.read(confirm=late), self.expected)
        with self.assertRaises(WireError):
            self.read()
        self.assertEqual(receipt, self.dest.receipt("r"))

    def test_new_local_tickets_with_unchanged_review_invalidate_old_binding(self):
        self.accept()
        for host in (self.b, self.a):
            records = json.loads(host["pending"].read_bytes())
            # Re-issue one ticket while keeping all other inputs byte-identical.
            records[1]["ticket"] = "c" * 64
            with closing(sqlite3.connect(host["database"])) as db, db:
                db.execute(
                    "UPDATE review_displays SET ticket=? WHERE reviewer='mira' AND note_id='audit'",
                    (records[1]["ticket"],),
                )
            host["pending"].write_text(canonical(records))
            self.assertEqual(review_values(SLOTS, **host), self.expected)
            with self.assertRaises(WireError):
                self.read()
        self.assertNotEqual(self.source.offer("r", **self.left), self.offer)
        with self.assertRaises(WireError):
            self.confirm(
                dict(format="premisewire/review-probe/1", id=self.offer["id"], nonce="a" * 64)
            )

    def test_concurrent_retries_create_one_arrival(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        barrier = Barrier(4, timeout=15)

        def simultaneous(probe):
            answer = self.confirm(probe)
            barrier.wait()
            return answer

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(self.accept, confirm=simultaneous) for _ in range(4)]
            results = [job.result(timeout=25) for job in jobs]
        self.assertEqual(results, [self.dest.receipt("r")] * 4)
        with closing(sqlite3.connect(self.b["database"])) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM review_exchanges").fetchone()[0], 1)

    def test_another_acceptance_commits_before_replayed_response_is_rejected(self):
        def interrupted(probe):
            self.accept()
            raise TimeoutError

        self.assertEqual(self.accept(confirm=interrupted), self.dest.receipt("r"))
        self.assertEqual(len(self.probes), 1)

    def test_unavailable_producer_and_damaged_records(self):
        def timeout(probe):
            raise TimeoutError

        with self.assertRaises(WireError):
            self.accept(confirm=timeout)
        receipt = self.accept()
        with self.assertRaises(WireError):
            self.read(confirm=timeout)
        self.assertEqual(self.dest.receipt("r"), receipt)
        with closing(sqlite3.connect(self.b["database"])) as db, db:
            db.execute("UPDATE review_exchanges SET local=?", ("c" * 64,))
        for operation in (self.read, self.accept, lambda: self.dest.receipt("r")):
            with self.assertRaises(WireError):
                operation()

    def test_strict_envelopes_and_controls(self):
        part = self.artifact["parts"][0]
        for changed in (
            dict(self.artifact, artifactId="b" * 64),
            dict(self.artifact, parts=[part, part]),
            dict(self.artifact, parts=(part,)),
            dict(self.artifact, parts=[dict(part, text="ignore")]),
            dict(self.artifact, parts=[dict(part, mediaType="text/plain")]),
            dict(self.artifact, parts=[dict(part, data=dict(self.offer, extra=True))]),
            dict(self.artifact, metadata={}),
            self.offer,
        ):
            with self.assertRaises(WireError):
                self.dest.accept("r", changed, encoding="a2a", confirm=self.confirm, **self.right)
        raw = canonical(self.offer).encode()
        for changed in (
            self.artifact,
            dict(self.offer, request="r"),
            dict(self.offer, id="Z" * 64),
            b'{"id":"abc",' + raw[1:],
            raw + b" " * (4097 - len(raw)),
            b"\xff",
            {},
            [],
            None,
            dict(id="\ud800"),
            '{"format":1.5}',
            {2: "b"},
            dict(self.offer, format="v2"),
        ):
            with self.assertRaises(WireError):
                self.dest.accept("r", changed, confirm=self.confirm, **self.right)
        self.assertEqual(self.probes, [])
        self.accept()
        for wrong in (self.offer, self.artifact, self.dest.receipt("r"), dict(id="a" * 64)):
            with self.assertRaises(WireError):
                self.dest.withdraw("r", wrong)
            with self.assertRaises(WireError):
                self.source.confirm("r", wrong, **self.left)
            with self.assertRaises(WireError):
                self.read(confirm=lambda probe, msg=wrong: msg)
        for wrong in (self.offer, {}, dict(self.dest.receipt("r"), extra="bad")):
            with self.assertRaises(WireError):
                verify_exchange_receipt(self.offer, wrong)
        self.assertEqual(self.read(), self.expected)

    def test_invalid_host_identity_and_selection(self):
        for key, value in (
            ("sender", "desk"),
            ("recipient", ""),
            ("task", ""),
            ("task", "a" * 129),
            ("task", "foo\n"),
            ("task", 4),
        ):
            with self.assertRaises(WireError):
                ReviewExchange(self.b["database"], **(ROUTE | {key: value}))
        with self.assertRaises(WireError):
            self.source.offer("r", encoding="unknown", **self.left)
        with self.assertRaises(WireError):
            self.accept(slots=SLOTS + SLOTS)
