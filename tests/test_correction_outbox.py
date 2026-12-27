"""Drive real receiver tickets through the sender, controlling only stalls and retry time."""

import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, call, patch

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet, prepare, receive


class OutboxTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = folder / "out ? #.sqlite"
        self.queue = pw.CorrectionQueue.create(folder / "review.db")
        self.host = Reader()
        self.packet = {"one": prepare(self.queue, self.host, "one", "qa:4")}
        self.authorize = Mock(return_value=True)

    def create(self, **options):
        return self.enterContext(pw.CorrectionOutbox.create(self.path, self.authorize, **options))

    def start(self, *names, stall=False, **limits):
        for name in names:
            self.packet[name] = prepare(self.queue, self.host, name, "qa:4")
        self.started, self.release = Event(), Event()

        def resolve(caller, key):
            if stall and key == "one":
                self.started.set()
                if not self.release.wait(15):
                    raise TimeoutError
            return pw.CorrectionAction(
                self.host.current,
                REQUEST,
                "qa:4",
                conversation=key,
                stage="expanded",
                **self.host.access,
            )

        receiver = self.enterContext(pw.CorrectionReceiver(self.queue, resolve, **limits))
        self.addCleanup(self.release.set)
        return receiver

    def add(self, box, key, caller="qa"):
        self.assertIs(box.enqueue(self.packet[key], caller=caller, action=key), True)

    def pump(self, box, receiver):
        updates = box.pump(receiver)
        self.assertIsInstance(updates, tuple)
        for event in updates:
            self.assertIsInstance(event, pw.CorrectionUpdate)
            if event.status != "confirmed":
                self.assertIsNone(event.receipt)
        return [(e.action, e.status) for e in updates]

    def test_constructor_checks_options_and_never_initializes_an_existing_file(self):
        async def async_check(*args):
            return True

        def generator(*args):
            yield True

        create = pw.CorrectionOutbox.create
        for check in (None, True, async_check, generator):
            self.assertRaises(pw.WireError, create, self.path, check)
        for bad in (0, True, 1.0, 65537):
            self.assertRaises(pw.WireError, create, self.path, self.authorize, capacity=bad)
        for bad in ("FAIR", None, []):
            self.assertRaises(pw.WireError, create, self.path, self.authorize, policy=bad)
        self.assertFalse(self.path.exists())
        for bad in (None, "", ":memory:", self.path.parent, self.queue.path):
            self.assertRaises(pw.WireError, create, bad, self.authorize)
            self.assertRaises(pw.WireError, pw.CorrectionOutbox, bad, self.authorize)
        self.assertRaises(pw.WireError, pw.CorrectionOutbox, self.path, self.authorize)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.queue.entries(), [])

    def test_single_owner_and_capacity_persist_across_close(self):
        box = self.create(capacity=2)
        self.assertRaises(pw.WireError, pw.CorrectionOutbox, self.path, self.authorize)
        self.assertRaises(pw.WireError, pw.CorrectionOutbox.create, self.path, self.authorize)
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertRaises(pw.WireError, pool.submit(box.items).result, timeout=10)
        self.add(box, "one")
        self.assertRaises(pw.WireError, box.enqueue, self.packet["one"], caller="qa", action="one")
        self.add(box, "one", "other")
        before = box.items()
        self.assertIsInstance(before, tuple)
        self.assertEqual([(d.caller, d.action) for d in before], [("qa", "one"), ("other", "one")])
        self.assertIsInstance(before[0], pw.CorrectionDelivery)
        self.assertFalse(hasattr(before[0], "packet"))
        with self.assertRaises(FrozenInstanceError):
            before[0].status = "pending"
        box.close()
        box.close()
        self.assertRaises(pw.WireError, box.items)
        with pw.CorrectionOutbox(self.path, self.authorize) as reopened:
            self.assertIs(reopened.enqueue(self.packet["one"], caller="new", action="one"), False)
            self.assertEqual(reopened.items(), before)
            self.assertEqual(reopened.pending, 2)
        self.authorize.assert_not_called()

    @unittest.skipUnless(os.name == "posix", "requires moving or removing an open file")
    def test_missing_or_replaced_outbox_cannot_acknowledge_new_work(self):
        for change in ("unlink", "replace"):
            with self.subTest(change=change):
                path = self.path.with_name(change)
                with pw.CorrectionOutbox.create(path, self.authorize) as box:
                    if change == "unlink":
                        path.unlink()
                    else:
                        path.rename(path.with_name("original"))
                        path.write_bytes(b"unrelated file")
                    self.assertRaises(
                        pw.WireError, box.enqueue, self.packet["one"], caller="qa", action="one"
                    )
                if change == "replace":
                    self.assertEqual(path.read_bytes(), b"unrelated file")
                else:
                    self.assertFalse(path.exists())
        self.authorize.assert_not_called()

    def test_inherited_connection_is_rejected_even_on_same_thread(self):
        box = self.create()
        self.add(box, "one")
        with patch("premisewire.correction_outbox.os.getpid", return_value=os.getpid() + 1):
            self.assertRaises(pw.WireError, box.items)
            self.assertRaises(pw.WireError, box.close)
        self.assertEqual(box.pending, 1)

    def test_recovered_show_all_never_acknowledges_a_later_final_choice(self):
        inputs = self.host.current, REQUEST
        options = dict(view="short", **self.host.access)
        menu = encode(pw.correction_choices(*inputs, **options))
        more = encode(pw.answer_correction_choices(menu, *inputs, "all", **options))
        data = packet(more, "one", "short")
        binding = pw.CorrectionAction(
            *inputs, "all", conversation="one", stage="short", **self.host.access
        )
        route = dict(caller="qa", action="open")
        with self.create() as box, pw.CorrectionReceiver(self.queue, lambda *_: binding) as desk:
            self.assertTrue(box.enqueue(data, **route))
            self.assertEqual(self.pump(box, desk), [("open", "pending")])
        receive(self.queue, self.host, self.packet["one"], "one", "expanded", "qa:4")
        with pw.CorrectionOutbox(self.path, self.authorize) as box:
            box.recover(**route)
            with pw.CorrectionReceiver(self.queue, lambda *_: binding) as desk:
                self.assertEqual(self.pump(box, desk), [("open", "pending")])
            (ack,) = box.pump(desk)
            self.assertEqual(ack.status, "confirmed")
            self.assertLessEqual(ack.admitted_ns, ack.finished_ns)
            self.assertEqual(
                ack.receipt,
                dict(conversation="one", stage="short", sequence=None, outcome="duplicate"),
            )
        self.assertEqual(self.queue.status("one"), dict(stage="recorded", sequence=1))

    def test_failed_receipt_removal_keeps_all_confirmations_for_next_pump(self):
        box = self.create()
        receiver = self.start("two")
        self.add(box, "one")
        self.add(box, "two", "other")
        self.assertEqual(self.pump(box, receiver), [("one", "pending"), ("two", "pending")])
        receiver.close(timeout=10)
        # Inject a storage failure on the second deletion after both decisions committed.
        box._db.execute("""CREATE TEMP TRIGGER fail BEFORE DELETE ON outbox
            WHEN OLD.action='two' BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
        self.assertRaises(pw.WireError, box.pump, receiver)
        self.assertEqual(box.pending, 2)
        box._db.execute("DROP TRIGGER fail")
        events = box.pump(receiver)
        self.assertEqual(
            [(e.action, e.status, e.receipt["sequence"]) for e in events],
            [("one", "confirmed", 1), ("two", "confirmed", 2)],
        )
        self.assertEqual(box.pending, 0)
        self.assertEqual(self.authorize.call_count, 2)
        self.assertEqual(len(self.queue.entries()), 2)

    def test_reopening_checks_capacity_and_validates_every_saved_packet(self):
        for index, statement in enumerate(
            (
                "UPDATE settings SET capacity=1",
                "UPDATE outbox SET packet=x'7b7d' WHERE caller='other'",
                "UPDATE outbox SET caller='INVALID' WHERE caller='other'",
            )
        ):
            with self.subTest(statement=statement):
                path = self.path.with_name(f"invalid-{index}.db")
                with pw.CorrectionOutbox.create(path, self.authorize) as box:
                    self.add(box, "one")
                    self.add(box, "one", "other")
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute(statement)
                self.assertRaises(pw.WireError, pw.CorrectionOutbox, path, self.authorize)
        self.authorize.assert_not_called()

    def test_malformed_packet_key_or_receiver_fails_before_authorization(self):
        box = self.create()
        data = self.packet["one"]
        for bad in (
            b"",
            b"[]",
            b"{}",
            data + b" ",
            b"x" * 1025,
            bytearray(data),
            data.decode(),
            None,
            data.replace(b'"expanded"', b'"short"'),
        ):
            self.assertRaises(pw.WireError, box.enqueue, bad, caller="qa", action="one")
        for bad in (None, "", "A", "a\n", "a" * 49, False, []):
            self.assertRaises(pw.WireError, box.enqueue, data, caller=bad, action="one")
            self.assertRaises(pw.WireError, box.enqueue, data, caller="qa", action=bad)
        self.assertEqual(box.pending, 0)
        self.add(box, "one")
        self.assertRaises(pw.WireError, box.pump, self.queue)
        self.assertEqual(box.items()[0].status, "ready")
        self.authorize.assert_not_called()

    def test_receiver_admission_reserves_capacity_until_confirmed(self):
        box = self.create(capacity=1)
        receiver = self.start("two", stall=True)
        self.add(box, "one")
        for status in ("ready", "pending"):
            self.assertEqual(box.items()[0].status, status)
            for method in (box.discard, box.recover):
                self.assertRaises(pw.WireError, method, caller="qa", action="one")
            self.assertIs(box.enqueue(self.packet["two"], caller="qa", action="two"), False)
            if status == "ready":
                self.assertEqual(self.pump(box, receiver), [("one", "pending")])
                self.assertTrue(self.started.wait(10))
        self.assertEqual(box.pump(receiver), ())
        self.assertEqual(self.queue.entries(), [])
        self.release.set()
        receiver.close(timeout=10)
        self.assertEqual(box.pending, 1)
        (event,) = box.pump(receiver)
        self.assertEqual((event.caller, event.action, event.status), ("qa", "one", "confirmed"))
        self.assertEqual(
            event.receipt,
            dict(conversation="one", stage="expanded", sequence=1, outcome="recorded"),
        )
        with self.assertRaises(FrozenInstanceError):
            event.status = "ready"
        self.assertEqual(box.pending, 0)
        self.assertEqual(box.pump(receiver), ())
        self.authorize.assert_called_once_with("qa", "one", self.packet["one"])
        self.add(box, "two")

    def test_denials_are_retained_without_retry_or_blocking_later_work(self):
        box = self.create(policy="immediate")
        receiver = self.start()
        self.authorize.side_effect = [False, 1, None, RuntimeError("private callback"), True]
        for key in ("a", "b", "c", "d", "one"):
            self.assertTrue(box.enqueue(self.packet["one"], caller="qa", action=key))
        events = box.pump(receiver)
        self.assertEqual([e.status for e in events], ["denied"] * 4 + ["pending"])
        self.assertNotIn("private callback", repr(events))
        receiver.close(timeout=10)
        self.assertEqual(self.pump(box, receiver), [("one", "confirmed")])
        self.assertEqual(box.pump(receiver), ())
        self.assertEqual(self.authorize.call_count, 5)
        self.assertEqual(box.pending, 4)
        for key in ("a", "b", "c", "d"):
            self.assertRaises(pw.WireError, box.recover, caller="qa", action=key)
            box.discard(caller="qa", action=key)
        self.assertEqual(box.items(), ())

    def test_callback_cannot_reenter_sender(self):
        box = self.create()
        receiver = self.start()
        self.add(box, "one")

        def attempt(*args):
            with self.assertRaises(pw.WireError):
                box.enqueue(self.packet["one"], caller="other", action="one")
            with self.assertRaises(pw.WireError):
                box.close()
            return True

        self.authorize.side_effect = attempt
        self.assertEqual(self.pump(box, receiver), [("one", "pending")])
        receiver.close(timeout=10)
        self.assertEqual(self.pump(box, receiver), [("one", "confirmed")])
        self.assertEqual(box.pending, 0)

    def test_receiver_refusal_requires_manual_recovery_and_fresh_authorization(self):
        box = self.create()
        receiver = self.start(stall=True)
        self.add(box, "one")
        self.assertEqual(self.pump(box, receiver), [("one", "pending")])
        self.assertTrue(self.started.wait(10))
        self.host.generation += 1
        self.release.set()
        receiver.close(timeout=10)
        self.assertEqual(self.pump(box, receiver), [("one", "uncertain")])
        self.assertEqual(box.pump(receiver), ())
        self.assertEqual(self.authorize.call_count, 1)
        box.recover(caller="qa", action="one")
        self.authorize.return_value = False
        self.assertEqual(self.pump(box, receiver), [("one", "denied")])
        self.assertEqual(self.authorize.call_args_list, [call("qa", "one", self.packet["one"])] * 2)
        self.assertEqual(self.queue.entries(), [])

    def test_offer_exception_requires_reconciliation(self):
        box = self.create()
        receiver = self.start()
        receiver.close()
        self.add(box, "one")
        self.assertEqual(self.pump(box, receiver), [("one", "uncertain")])
        self.assertEqual(box.pump(receiver), ())
        box.discard(caller="qa", action="one")
        self.assertEqual(box.pending, 0)
        self.assertRaises(pw.WireError, box.discard, caller="qa", action="one")

    def test_busy_stops_one_lane_and_new_traffic_can_use_another(self):
        box = self.create(policy="immediate")
        receiver = self.start("two", "three", "four", stall=True, capacity=3, per_caller=1)
        for key in ("one", "two", "three"):
            self.add(box, key)
        self.assertEqual(self.pump(box, receiver), [("one", "pending"), ("two", "busy")])
        self.assertTrue(self.started.wait(10))
        self.add(box, "four", "other")
        self.assertEqual(self.pump(box, receiver), [("two", "busy"), ("four", "pending")])
        self.assertEqual([d.status for d in box.items()], ["pending", "ready", "ready", "pending"])
        self.authorize.side_effect = lambda caller, key, packet: key != "two"
        self.assertEqual(self.pump(box, receiver), [("two", "denied"), ("three", "busy")])
        self.release.set()
        receiver.close(timeout=10)
        next_receiver = self.start()
        updates = self.pump(box, next_receiver)
        self.assertCountEqual(updates[:-1], [("one", "confirmed"), ("four", "confirmed")])
        self.assertEqual(updates[-1], ("three", "pending"))
        next_receiver.close(timeout=10)
        self.assertEqual(self.pump(box, next_receiver), [("three", "confirmed")])
        self.assertEqual(
            [e["conversation"] for e in self.queue.entries()], ["one", "four", "three"]
        )
        self.assertEqual([(d.action, d.status) for d in box.items()], [("two", "denied")])

    def test_fair_limits_each_caller_even_with_free_slots(self):
        box = self.create()
        receiver = self.start("two", "three", stall=True)
        self.add(box, "one")
        self.add(box, "two")
        self.add(box, "three", "other")
        self.assertEqual(self.pump(box, receiver), [("one", "pending"), ("three", "pending")])
        self.assertTrue(self.started.wait(10))
        self.assertEqual(box.pump(receiver), ())
        self.assertEqual(receiver.pending, 2)
        self.release.set()
        receiver.close(timeout=10)
        next_receiver = self.start()
        updates = self.pump(box, next_receiver)
        self.assertEqual(updates[-1], ("two", "pending"))
        next_receiver.close(timeout=10)
        self.assertEqual(self.pump(box, next_receiver), [("two", "confirmed")])
        self.assertEqual(box.pending, 0)

    @patch("premisewire.correction_outbox.monotonic_ns", return_value=1_000_000_000)
    def test_fair_rotates_a_successful_caller_behind_a_busy_caller(self, clock):
        box = self.create()
        receiver = self.start("two", "three", stall=True, capacity=1)
        self.add(box, "one")
        self.add(box, "two")
        self.add(box, "three", "other")
        self.assertEqual(self.pump(box, receiver), [("one", "pending"), ("three", "busy")])
        self.assertTrue(self.started.wait(10))
        self.release.set()
        receiver.close(timeout=10)
        clock.return_value += 1_000_000
        next_receiver = self.start()
        self.assertEqual(
            self.pump(box, next_receiver),
            [
                ("one", "confirmed"),
                ("three", "pending"),
                ("two", "pending"),
            ],
        )
        next_receiver.close(timeout=10)
        self.assertCountEqual(
            self.pump(box, next_receiver),
            [
                ("three", "confirmed"),
                ("two", "confirmed"),
            ],
        )
        self.assertEqual([e["conversation"] for e in self.queue.entries()], ["one", "three", "two"])

    @patch("premisewire.correction_outbox.monotonic_ns", return_value=1_000_000_000)
    def test_backoff_retries_only_the_head_at_each_deadline_and_caps_delay(self, clock):
        receiver = self.start("two", "three", stall=True, capacity=1)
        receiver.offer(self.packet["one"], caller="other", action="one")
        self.assertTrue(self.started.wait(10))
        for policy in ("backoff", "fair"):
            with self.subTest(policy=policy):
                self.authorize.reset_mock()
                path = self.path.with_name(policy)
                with pw.CorrectionOutbox.create(path, self.authorize, policy=policy) as box:
                    self.add(box, "two")
                    self.add(box, "three")
                    self.assertEqual(self.pump(box, receiver), [("two", "busy")])
                    for delay in (1, 2, 4, 8, 16, 16, 16):
                        clock.return_value += delay * 1_000_000 - 1
                        self.assertEqual(box.pump(receiver), ())
                        clock.return_value += 1
                        self.assertEqual(self.pump(box, receiver), [("two", "busy")])
                    self.assertEqual(
                        self.authorize.call_args_list, [call("qa", "two", self.packet["two"])] * 8
                    )
