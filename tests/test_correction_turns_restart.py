"""Exercise ordered delivery against real reviewers, including lost receipts and stalls."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet, prepare


class TurnRestartTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "sender.db"
        self.queue = pw.CorrectionQueue.create(root / "review.db")
        self.desk = Reader()
        self.routes = {}
        self.authorize = Mock(return_value=True)
        self.box = self.enterContext(pw.CorrectionOutbox.create(self.path, self.authorize))
        self.turns = pw.CorrectionTurns(self.box, self.route, limit=2)

    def route(self, caller, action):
        return self.routes[caller, action]

    def resolve(self, caller, action):
        opening = action == "open"
        return pw.CorrectionAction(
            self.desk.current,
            REQUEST,
            "all" if opening else "qa:4",
            conversation=self.route(caller, action).conversation,
            stage="short" if opening else "expanded",
            **self.desk.access,
        )

    def add(self, name, *, caller="qa", group=None, followup=False):
        data = prepare(self.queue, self.desk, name, "qa:4")
        self.routes[caller, name] = pw.CorrectionRoute(name, group=group or name, followup=followup)
        self.assertTrue(self.box.enqueue(data, caller=caller, action=name))
        return data

    def step(self):
        # Drain the worker before the next pass without collecting its new tickets.
        with pw.CorrectionReceiver(self.queue, self.resolve) as receiver:
            return self.turns.pump(receiver)

    def restart(self):
        self.box.close()
        self.queue = pw.CorrectionQueue(self.queue.path)
        self.box = self.enterContext(pw.CorrectionOutbox(self.path, self.authorize))
        self.turns = pw.CorrectionTurns(self.box, self.route, limit=2)

    def test_lost_followup_receipt_cannot_reset_the_bypass_allowance(self):
        old = self.add("old")
        first = self.add("first", followup=True)
        second = self.add("second", followup=True)
        self.assertEqual(self.step(), (pw.CorrectionUpdate("qa", "first", "pending"),))
        self.restart()
        self.assertEqual(self.queue.status("first"), dict(stage="recorded", sequence=1))
        self.assertEqual([r.status for r in self.box.items()], ["ready", "uncertain", "ready"])
        self.box.recover(caller="qa", action="first")
        # Even with a second bypass available before restart, serve the old head first.
        self.assertEqual(self.step(), (pw.CorrectionUpdate("qa", "old", "pending"),))
        receipts = [u.receipt for _ in range(3) for u in self.step() if u.status == "confirmed"]
        self.assertEqual(
            [(r["conversation"], r["outcome"], r["sequence"]) for r in receipts],
            [("old", "recorded", 2), ("first", "duplicate", 1), ("second", "recorded", 3)],
        )
        self.assertEqual(
            self.authorize.call_args_list,
            [
                call("qa", "first", first),
                call("qa", "old", old),
                call("qa", "first", first),
                call("qa", "second", second),
            ],
        )
        self.assertEqual(self.box.pending, 0)
        self.assertEqual(
            [r["conversation"] for r in self.queue.entries()], ["first", "old", "second"]
        )

    def test_stall_then_refusal_holds_dependent_work_across_restart(self):
        started, release = Event(), Event()

        def resolve(caller, action):
            if action == "stalled":
                started.set()
                release.wait(15)
                return None
            return self.resolve(caller, action)

        stalled = self.add("stalled", group="shared")
        with pw.CorrectionReceiver(self.queue, resolve, capacity=2) as receiver:
            try:
                self.assertEqual(
                    self.turns.pump(receiver), (pw.CorrectionUpdate("qa", "stalled", "pending"),)
                )
                self.assertTrue(started.wait(10))
                self.add("linked", caller="ops", group="shared", followup=True)
                self.add("later", followup=True)
                self.add("free", caller="other")
                self.assertEqual(
                    self.turns.pump(receiver), (pw.CorrectionUpdate("other", "free", "pending"),)
                )
                self.assertEqual(receiver.pending, 2)
            finally:
                release.set()
        self.assertCountEqual(
            [(u.action, u.status) for u in self.step()],
            [("stalled", "uncertain"), ("free", "confirmed")],
        )
        self.restart()
        self.authorize.reset_mock()
        self.assertEqual(self.step(), ())
        self.authorize.assert_not_called()
        self.authorize.return_value = False
        self.box.recover(caller="qa", action="stalled")
        self.assertEqual(self.step(), (pw.CorrectionUpdate("qa", "stalled", "denied"),))
        self.assertEqual(self.step(), ())
        self.authorize.assert_called_once_with("qa", "stalled", stalled)
        self.assertEqual([r["conversation"] for r in self.queue.entries()], ["free"])

    def test_uncertain_show_all_blocks_expanded_reply_even_under_a_different_group(self):
        desk = self.desk
        inputs = desk.current, REQUEST
        options = dict(view="short", **desk.access)
        desk.menu = encode(pw.correction_choices(*inputs, **options))
        self.queue.register("map", desk.menu, *inputs, **options)
        desk.more = encode(pw.answer_correction_choices(desk.menu, *inputs, "all", **options))
        desk.expand()
        reply = encode(pw.answer_expanded_choices(*desk.answer_inputs("qa:4"), **desk.access))
        self.routes["qa", "open"] = pw.CorrectionRoute("map", group="opening")
        self.routes["ops", "pick"] = pw.CorrectionRoute("map", group="answer", followup=True)
        entries = [
            pw.OutboxEntry(packet(desk.more, "map", "short"), caller="qa", action="open"),
            pw.OutboxEntry(packet(reply, "map", "expanded"), caller="ops", action="pick"),
        ]
        self.assertTrue(pw.enqueue_corrections(self.box, entries))
        self.assertEqual(self.step(), (pw.CorrectionUpdate("qa", "open", "pending"),))
        self.restart()
        self.assertEqual(self.queue.status("map"), dict(stage="expanded", sequence=None))
        self.assertEqual(self.step(), ())
        self.box.recover(caller="qa", action="open")
        self.assertEqual(self.step(), (pw.CorrectionUpdate("qa", "open", "pending"),))
        opening, pick = self.step()
        self.assertEqual(
            opening.receipt,
            dict(conversation="map", stage="short", outcome="duplicate", sequence=None),
        )
        self.assertEqual(pick, pw.CorrectionUpdate("ops", "pick", "pending"))
        (final,) = self.step()
        self.assertEqual(
            final.receipt,
            dict(conversation="map", stage="expanded", outcome="recorded", sequence=1),
        )
        self.assertEqual(self.box.pending, 0)
