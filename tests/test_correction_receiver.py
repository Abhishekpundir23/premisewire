"""Real queue deliveries with a controlled backlog, live grants and independent action keys."""

import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter_ns
from unittest.mock import Mock, patch

import premisewire as pw
from examples.correction_choices_demo import REQUEST, journal
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "review.db"
        self.queue = pw.CorrectionQueue.create(self.path)
        self.desk = Reader()
        inputs = self.desk.current, REQUEST
        opts = dict(view="short", **self.desk.access)
        self.menu = encode(pw.correction_choices(*inputs, **opts))
        self.reply = encode(pw.answer_correction_choices(self.menu, *inputs, "qa:4", **opts))
        self.actions = {}

    def register(self, *names):
        for name in names:
            self.queue.register(
                name, self.menu, self.desk.current, REQUEST, view="short", **self.desk.access
            )
            self.actions[name] = pw.CorrectionAction(
                self.desk.current,
                REQUEST,
                "qa:4",
                conversation=name,
                stage="short",
                **self.desk.access,
            )

    def resolve(self, caller, key):
        return self.actions[key]

    def start(self, resolve=None, **limits):
        self.receiver = self.enterContext(
            pw.CorrectionReceiver(self.queue, resolve or self.resolve, **limits)
        )
        return self.receiver

    def send(self, name, caller="qa", *, key=None):
        return self.receiver.offer(
            packet(self.reply, name, "short"), caller=caller, action=name if key is None else key
        )

    def block_first(self):
        # Hold the writer during a real permission lookup. No sleeps or timing assertions.
        started, self.release = Event(), Event()
        self.addCleanup(self.release.set)

        def slow_grant():
            started.set()
            if not self.release.wait(10):
                raise TimeoutError("test did not release the grant lookup")
            return self.desk.latest()

        self.actions["first"] = replace(self.actions["first"], latest=slow_grant)
        ticket = self.send("first")
        self.assertTrue(started.wait(10))
        return ticket

    def test_active_request_counts_toward_both_limits_and_timeout_does_not_cancel(self):
        self.register("first", "second", "third", "last")
        receiver = self.start(capacity=3, per_caller=2)
        first = self.block_first()
        self.assertIsInstance(first, pw.CorrectionTicket)
        self.assertFalse(first.done())
        self.assertIsNone(first.finished_ns)
        self.assertRaises(TimeoutError, first.result, timeout=0)
        for bad in (-1, True, float("nan"), float("inf"), "1", 10**100):
            self.assertRaises(pw.WireError, first.result, timeout=bad)
            self.assertRaises(pw.WireError, receiver.close, timeout=bad)
        second = self.send("second")
        self.assertIsNone(self.send("third"))
        third = self.send("third", caller="other")
        self.assertEqual(receiver.pending, 3)
        self.assertIsNone(self.send("last", caller="last"))
        self.assertFalse(second.done())
        self.assertFalse(third.done())
        before = perf_counter_ns()
        self.release.set()
        receiver.close(timeout=10)
        self.assertEqual(receiver.pending, 0)
        for ticket in (first, second, third):
            self.assertTrue(ticket.done())
            self.assertLessEqual(ticket.admitted_ns, before)
            self.assertLessEqual(before, ticket.finished_ns)
            self.assertLessEqual(ticket.finished_ns, perf_counter_ns())
            self.assertEqual(ticket.result(timeout=0)["outcome"], "recorded")
        self.assertEqual(
            [r["conversation"] for r in self.queue.entries()], ["first", "third", "second"]
        )

    def test_fifo_round_robin_and_an_abandoned_ticket_cannot_hold_capacity(self):
        self.register("first", "a1", "a2", "a3", "b1", "b2", "c1", "last")
        self.start(capacity=7)
        self.block_first()
        self.send("a1", caller="a")
        self.send("a2", caller="a")
        tail = self.send("a3", caller="a")
        for name in ("b1", "b2", "c1"):
            self.assertIsNotNone(self.send(name, caller=name[0]))
        self.release.set()
        self.assertEqual(tail.result(timeout=10)["sequence"], 7)
        self.assertEqual(self.send("last").result(timeout=10)["sequence"], 8)
        self.receiver.close(timeout=10)
        self.assertEqual(self.receiver.pending, 0)
        self.assertEqual(
            [r["conversation"] for r in self.queue.entries()],
            ["first", "a1", "b1", "c1", "a2", "b2", "a3", "last"],
        )

    def test_resolve_each_queued_action_at_service_time(self):
        self.register("first", "renewed", "changed", "revoked", "ok")
        resolve = Mock(side_effect=lambda caller, key: self.actions[key])
        self.start(resolve)
        first = self.block_first()
        delayed = [self.send(n, caller="ops") for n in ("renewed", "changed", "revoked")]
        last = self.send("ok", caller="ops")
        resolve.assert_called_once_with("qa", "first")
        changed = journal(withdrawn=True)
        self.actions["changed"] = replace(
            self.actions["changed"],
            journal=changed,
            latest=lambda: dict(self.desk.latest(), pin=changed.pin),
        )
        self.actions["renewed"] = replace(
            self.actions["renewed"], latest=lambda: dict(self.desk.latest(), generation=2)
        )
        self.actions["revoked"] = replace(self.actions["revoked"], latest=lambda: None)
        self.release.set()
        self.assertEqual(first.result(timeout=10)["sequence"], 1)
        for ticket in delayed:
            self.assertRaises(pw.WireError, ticket.result, timeout=10)
        self.assertEqual(last.result(timeout=10)["sequence"], 2)
        self.assertEqual([r["conversation"] for r in self.queue.entries()], ["first", "ok"])

    def test_grant_can_change_between_samples_during_a_retry(self):
        self.register("east")
        self.start()
        original = self.send("east")
        result = original.result(timeout=10)
        result["sequence"] = 999
        self.assertEqual(original.result()["sequence"], 1)
        grant = self.desk.latest()
        self.actions["east"] = replace(
            self.actions["east"], latest=Mock(side_effect=[grant, dict(grant, generation=2)])
        )
        self.assertRaises(pw.WireError, self.send("east").result, timeout=10)
        self.actions["east"] = replace(self.actions["east"], latest=self.desk.latest)
        self.assertEqual(
            self.send("east").result(timeout=10),
            dict(conversation="east", stage="short", outcome="duplicate", sequence=1),
        )
        self.assertEqual(len(self.queue.entries()), 1)

    def test_packet_cannot_choose_its_own_route_or_selection(self):
        self.register("east", "west")
        self.actions["different"] = replace(self.actions["east"], selection=None)
        self.start(lambda caller, key: self.actions.get(key) if caller == "qa" else None)
        for ticket in (
            self.send("east", key="west"),
            self.send("east", key="different"),
            self.send("east", caller="other"),
            self.send("east", key="unknown"),
        ):
            self.assertRaises(pw.WireError, ticket.result, timeout=10)
        self.assertEqual(self.queue.entries(), [])
        self.assertEqual(self.send("west").result(timeout=10)["sequence"], 1)

    def test_host_failure_and_bad_resolution_do_not_stop_the_writer(self):
        self.register("east")
        resolve = Mock(
            side_effect=[RuntimeError("private resolver detail"), {}, self.actions["east"]]
        )
        self.start(resolve)
        for _ in range(2):
            ticket = self.send("east")
            with self.assertRaises(pw.WireError) as caught:
                ticket.result(timeout=10)
            self.assertNotIn("private resolver detail", str(caught.exception))
            self.assertTrue(ticket.done())
            self.assertIsInstance(ticket.finished_ns, int)
            self.assertEqual(self.queue.entries(), [])
        self.assertEqual(self.send("east").result(timeout=10)["outcome"], "recorded")

    def test_rollback_before_commit_never_returns_success(self):
        self.register("east")
        self.start()
        original = self.queue._transaction
        pending, release = Event(), Event()
        self.addCleanup(release.set)

        @contextmanager
        def rollback(*, write=False):
            with original(write=write) as db:
                yield db
                if write and db.total_changes:
                    pending.set()
                    release.wait(10)
                    raise pw.WireError("aborted commit")

        with patch.object(self.queue, "_transaction", rollback):
            ticket = self.send("east")
            self.assertTrue(pending.wait(10))
            self.assertFalse(ticket.done())
            self.assertEqual(pw.CorrectionQueue(self.path).entries(), [])
            release.set()
            self.assertRaises(pw.WireError, ticket.result, timeout=10)
        self.assertEqual(self.queue.entries(), [])
        self.assertEqual(self.send("east").result(timeout=10)["sequence"], 1)

    def test_context_drains_expansion_answer_and_delayed_show_all_in_order(self):
        self.register("east")
        host = self.desk
        opening = self.menu, host.current, REQUEST
        more = encode(pw.answer_correction_choices(*opening, "all", view="short", **host.access))
        inputs = self.menu, more, host.current, REQUEST
        display = encode(pw.expand_correction_choices(*inputs, **host.access))
        answer = encode(pw.answer_expanded_choices(display, *inputs, None, **host.access))
        self.actions["show"] = replace(self.actions["east"], selection="all")
        self.actions["final"] = replace(self.actions["east"], stage="expanded", selection=None)
        show = packet(more, "east", "short")
        final = packet(answer, "east", "expanded")
        with pw.CorrectionReceiver(self.queue, self.resolve) as receiver:
            tickets = [
                receiver.offer(show, caller="qa", action="show"),
                receiver.offer(final, caller="qa", action="final"),
                receiver.offer(show, caller="qa", action="show"),
            ]
        self.assertEqual(receiver.pending, 0)
        replies = [t.result(timeout=0) for t in tickets]
        self.assertEqual(
            [(r["outcome"], r["sequence"]) for r in replies],
            [("expanded", None), ("recorded", 1), ("duplicate", None)],
        )
        self.assertEqual(
            self.queue.entries(),
            [dict(sequence=1, conversation="east", stage="expanded", selection=None)],
        )

    def test_close_timeout_stops_admission_and_a_second_close_drains(self):
        self.register("first", "next")
        receiver = self.start(capacity=2)
        first = self.block_first()
        last = self.send("next")
        self.assertRaises(TimeoutError, receiver.close, timeout=0)
        self.assertRaises(pw.WireError, self.send, "next")
        self.release.set()
        receiver.close(timeout=10)
        self.assertEqual([t.result(timeout=0)["sequence"] for t in (first, last)], [1, 2])
        self.assertRaises(pw.WireError, self.send, "first")

    def test_invalid_constructor_and_admission_never_reach_resolver(self):
        resolve = Mock()
        for limits in (
            dict(capacity=0),
            dict(capacity=True),
            dict(capacity=65537),
            dict(per_caller=1.0),
            dict(per_caller=0),
            dict(capacity=1, per_caller=2),
        ):
            self.assertRaises(pw.WireError, pw.CorrectionReceiver, self.queue, resolve, **limits)

        async def async_resolver(caller, key):
            return None

        self.assertRaises(pw.WireError, pw.CorrectionReceiver, self.queue, async_resolver)
        self.assertRaises(pw.WireError, pw.CorrectionReceiver, self.queue, None)
        self.assertRaises(pw.WireError, pw.CorrectionReceiver, None, resolve)
        receiver = self.start(resolve, capacity=1)
        data = packet(self.reply, "east", "short")
        for bad in (b"", b"x" * 1025, bytearray(data), memoryview(data), data.decode(), None):
            self.assertRaises(pw.WireError, receiver.offer, bad, caller="qa", action="east")
        for bad in ("", "Q", "qa\n", "a" * 49, None, True, []):
            self.assertRaises(pw.WireError, receiver.offer, data, caller=bad, action="east")
            self.assertRaises(pw.WireError, receiver.offer, data, caller="qa", action=bad)
        self.assertEqual(receiver.pending, 0)
        resolve.assert_not_called()

    def test_early_worker_exit_fails_waiters_and_closes_admission(self):
        self.register("first", "second")
        started, release = Event(), Event()

        def stop(caller, key):
            started.set()
            if not release.wait(10):
                raise TimeoutError
            raise SystemExit

        receiver = self.start(stop)
        self.addCleanup(release.set)
        first = self.send("first")
        self.assertTrue(started.wait(10))
        second = self.send("second")
        release.set()
        for ticket in (first, second):
            self.assertRaises(pw.WireError, ticket.result, timeout=10)
        self.assertRaises(pw.WireError, self.send, "second")
        receiver.close(timeout=10)
        self.assertEqual(receiver.pending, 0)
        self.assertEqual(self.queue.entries(), [])

    def test_repeated_reads_cannot_mutate_a_completed_receipt(self):
        self.register("east")
        self.start()
        ticket = self.send("east")
        ticket.result(timeout=10).update(sequence=99, outcome="duplicate")
        self.assertEqual(
            ticket.result(0),
            dict(conversation="east", stage="short", outcome="recorded", sequence=1),
        )
