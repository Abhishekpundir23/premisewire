"""The producer follows ticket dependencies through the authority's own commits."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.observer import RunObserver
from premisewire.protocol import decode
from premisewire.review_desk import ReviewDesk
from premisewire.review_exchange import ReviewExchange, withdraw_exchange_offer
from premisewire.review_outbox import ReviewOutbox
from premisewire.tracked import TrackedTurnStore


class ReviewOutboxTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(self.root / "build", "mira")
        self.db = self.host["database"]
        self.dest = self.root / "receiver.db"
        TrackedTurnStore.create(self.dest)
        self.inputs = {k: self.host[k] for k in ("feed", "pending", "packets", "expected")}
        self.inputs["slots"] = [dict(id="audit", field="receipt_current")]
        self.route = dict(recipient="pack", task="task-7", reviewer="mira", case_id="reviewtool")
        self.box = ReviewOutbox(self.db, sender="build")

    def issue(self, request="report", **changes):
        return self.box.issue(request, **(self.route | self.inputs | changes))

    def withdraw(self, item, **changes):
        route = {k: item[k] for k in ("sender", "recipient", "reviewer", "task", "case_id")}
        return ReviewExchange(self.dest, **(route | changes)).withdraw(
            item["request"], item["notice"]
        )

    def change(self, event):
        _change(event, self.host, self.notes)

    def subset(self):
        paths = {}
        for key in ("pending", "packets"):
            item = decode(self.inputs[key].read_bytes())[1]
            paths[key] = self.root / (key + ".json")
            paths[key].write_text(canonical([item]))
        return paths

    def test_reissue_binds_the_route_and_exact_offer_across_encodings(self):
        self.assertEqual(self.box.pending(), [])
        with self.assertRaises(WireError):
            self.box.acknowledge(1, {}, recipient="pack")
        offer = self.issue()
        source = ReviewExchange(self.db, sender="build", **self.route)
        self.assertEqual(offer, source.offer("report", **self.inputs))
        self.assertEqual(self.issue(encoding="a2a")["artifactId"], offer["id"])
        for changed in (
            dict(task="job-8"),
            self.subset(),
            dict(slots=[dict(id="brief", field="status")]),
        ):
            with self.subTest(changed=changed), self.assertRaises(WireError):
                self.issue(**changed)
        self.assertEqual(self.issue(), offer)
        self.change("revoke")
        (item,) = self.box.pending()
        self.assertEqual(
            item,
            dict(
                self.route,
                sender="build",
                sequence=1,
                request="report",
                notice=withdraw_exchange_offer(offer),
            ),
        )
        with self.assertRaises(WireError):
            self.issue(**self.subset())
        self.box.acknowledge(1, self.withdraw(item), recipient="pack")
        with self.assertRaises(WireError):
            self.issue(**self.subset())
        self.issue("replacement", **self.subset())
        self.assertEqual(self.box.pending(), [])

    def test_retirement_order_is_independent_of_issue_order(self):
        self.issue("older", **self.subset())
        self.issue("later")
        self.issue("later", recipient="qa")
        self.change("revoke")
        first = self.box.pending(limit=1)[0]
        self.assertEqual(first["request"], "later")
        self.change("confirm")
        self.change("publish")
        rest = self.box.pending(after=first["sequence"])
        self.assertEqual([x["request"] for x in rest], ["later", "older"])
        self.assertEqual(self.box.pending(), [first, *rest])
        self.assertEqual(self.box.pending(after=rest[-1]["sequence"]), [])
        self.assertEqual(len({x["notice"]["id"] for x in [first, *rest]}), 3)

    def test_mismatched_reply_cannot_close_another_route_or_a_later_request(self):
        self.issue("first")
        self.issue("second")
        self.change("revoke")
        a, b = self.box.pending()
        ack = self.withdraw(a)
        unknown = ReviewOutbox(self.db, sender="other")
        self.assertEqual(unknown.pending(), [])
        with self.assertRaises(WireError):
            unknown.acknowledge(a["sequence"], ack, recipient="pack")
        for sequence, peer, reply in (
            (a["sequence"], "qa", ack),
            (b["sequence"], "pack", ack),
            (a["sequence"], "pack", self.withdraw(a, task="wrong")),
            (a["sequence"], "pack", self.withdraw(a, reviewer="jo")),
            (a["sequence"], "pack", self.withdraw(dict(a, request="wrong"))),
            (a["sequence"], "pack", dict(ack, extra="field")),
            (a["sequence"], "pack", b'{"id":"duplicate","id":"again"}'),
            (100, "pack", ack),
        ):
            with self.subTest(reply=reply), self.assertRaises(WireError):
                self.box.acknowledge(sequence, reply, recipient=peer)
            self.assertEqual(self.box.pending(), [a, b])
        self.assertTrue(self.box.acknowledge(b["sequence"], self.withdraw(b), recipient="pack"))
        self.assertEqual(self.box.pending(), [a])
        self.assertTrue(
            self.box.acknowledge(a["sequence"], canonical(ack).encode(), recipient="pack")
        )
        self.assertFalse(self.box.acknowledge(a["sequence"], canonical(ack), recipient="pack"))
        with self.assertRaises(WireError):
            self.box.acknowledge(a["sequence"], self.withdraw(b), recipient="pack")
        self.assertEqual(self.box.pending(), [])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM review_watches").fetchone()[0], 0)

    def test_no_change_to_publication_or_bound_tickets_no_withdrawal(self):
        original = self.issue()
        history = decode(self.inputs["feed"].read_bytes())
        RunObserver(self.db).apply(history, case_id="reviewtool", expected=self.host["expected"])
        desk = ReviewDesk(self.db)
        desk.prepare(
            history,
            reviewer="mira",
            case_id="reviewtool",
            expected=self.host["expected"],
            notes=self.notes,
        )
        desk.prepare(
            b"",
            reviewer="jo",
            case_id="reviewtool",
            expected=self.host["expected"],
            notes=[dict(self.notes[0], version=2, grant="none")],
        )
        self.assertEqual(self.box.pending(), [])
        self.assertEqual(self.issue(), original)
        self.change("unavailable")
        with self.assertRaises(WireError):
            self.issue()
        self.assertEqual(self.box.pending(), [])
        self.change("publish")
        self.assertEqual(self.box.pending()[0]["notice"]["id"], original["id"])

    def test_a_request_from_another_sender_has_its_own_retries(self):
        first = self.issue()
        other = ReviewOutbox(self.db, sender="other")
        second = other.issue("report", **self.route, **self.inputs)
        self.assertNotEqual(first, second)
        self.change("publish")
        (item,) = self.box.pending()
        (peer,) = other.pending()
        self.assertEqual(item["notice"]["id"], first["id"])
        self.assertEqual(peer["notice"]["id"], second["id"])
        self.box.acknowledge(item["sequence"], self.withdraw(item), recipient="pack")
        self.assertEqual(other.pending(), [peer])
        self.assertEqual(self.box.pending(), [])

    def test_a_failure_queuing_one_recipient_rolls_back_the_whole_correction(self):
        original = self.issue()
        self.issue(recipient="qa")
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TRIGGER reject_second BEFORE INSERT ON review_outbox
                          WHEN EXISTS (SELECT 1 FROM review_outbox)
                          BEGIN SELECT RAISE(ABORT, 'queue failure'); END""")
        with self.assertRaises(WireError):
            self.change("revoke")
        self.assertEqual(self.box.pending(), [])
        self.assertEqual(self.issue(), original)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("DROP TRIGGER reject_second")
        self.change("revoke")
        self.assertEqual(len(self.box.pending()), 2)

    def test_pages_are_bounded_and_local_sequences_are_exact_integers(self):
        for options in (
            dict(after=-1),
            dict(after=2**53),
            dict(after=True),
            dict(limit=1.0),
            dict(limit=101),
            dict(limit=0),
            dict(limit=None),
        ):
            with self.subTest(options=options), self.assertRaises(WireError):
                self.box.pending(**options)
        self.issue()
        self.change("confirm")
        (item,) = self.box.pending(after=0, limit=100)
        ack = self.withdraw(item)
        for bad in (True, 1.0, "1", 0, -1, 2**53):
            with self.subTest(sequence=bad), self.assertRaises(WireError):
                self.box.acknowledge(bad, ack, recipient="pack")
        self.assertEqual(self.box.pending(), [item])

    def test_registration_stores_routing_metadata_without_tickets_or_report(self):
        self.issue()
        self.change("confirm")
        (item,) = self.box.pending()
        ack = self.withdraw(item)
        with closing(sqlite3.connect(self.db)) as db, db:
            values = [
                db.execute(f"SELECT * FROM {name}").fetchall()
                for name in ("review_issues", "review_watches", "review_outbox")
            ]
            for row in decode(self.inputs["pending"].read_bytes()):
                self.assertNotIn(row["ticket"], str(values))
            for marker in ("receipt_current", "supported", str(self.root), self.host["expected"]):
                self.assertNotIn(marker, str(values))
            db.execute("UPDATE review_issues SET task='misrouted'")
        with self.assertRaises(WireError):
            self.box.pending()
        with self.assertRaises(WireError):
            self.box.acknowledge(item["sequence"], ack, recipient="pack")

    def test_uncommitted_authority_changes_are_invisible_to_pollers(self):
        self.issue()
        with closing(sqlite3.connect(self.db)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("""UPDATE review_displays SET confirmed=1,seen=pending
                              WHERE reviewer='mira' AND note_id='brief'""")
            self.assertEqual(writer.execute("SELECT count(*) FROM review_outbox").fetchone()[0], 1)
            self.assertEqual(self.box.pending(), [])
            writer.rollback()
        self.assertEqual(self.box.pending(), [])
        self.issue()
        self.change("revoke")
        self.assertEqual(len(self.box.pending()), 1)

    def test_default_page_boundary_and_outstanding_retry(self):
        for n in range(101):
            self.issue(request=f"r-{n}")
        self.change("revoke")
        page = self.box.pending()
        self.assertEqual([row["request"] for row in page], [f"r-{n}" for n in range(100)])
        (last,) = self.box.pending(after=page[-1]["sequence"])
        self.assertEqual(last["request"], "r-100")
        job = page[45]
        self.box.acknowledge(job["sequence"], self.withdraw(job), recipient="pack")
        self.assertEqual(self.box.pending(), page[:45] + page[46:] + [last])
