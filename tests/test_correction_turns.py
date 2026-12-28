"""Check host-declared order with real reviewer decisions and controlled capacity."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, call, patch

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet


class TurnTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.queue = pw.CorrectionQueue.create(root / "review.db")
        self.authorize = Mock(return_value=True)
        self.box = self.enterContext(pw.CorrectionOutbox.create(root / "send.db", self.authorize))
        self.actions, self.routes = {}, {}
        self.host = Reader()
        self.opts = dict(view="short", **self.host.access)
        self.inputs = self.host.current, REQUEST
        self.host.menu = encode(pw.correction_choices(*self.inputs, **self.opts))

    def route(self, caller, action):
        return self.routes[caller, action]

    def resolve(self, caller, action):
        return self.actions[caller, action]

    def add(self, key, *, caller="qa", group=None, followup=False, choice="qa:4"):
        self.queue.register(key, self.host.menu, *self.inputs, **self.opts)
        data = encode(
            pw.answer_correction_choices(self.host.menu, *self.inputs, choice, **self.opts)
        )
        self.actions[caller, key] = pw.CorrectionAction(
            *self.inputs, choice, conversation=key, stage="short", **self.host.access
        )
        self.routes[caller, key] = pw.CorrectionRoute(key, group=group or key, followup=followup)
        raw = packet(data, key, "short")
        self.assertTrue(self.box.enqueue(raw, caller=caller, action=key))
        return raw

    def step(self, turns):
        # Closing drains admitted work before the next pass, without timing assumptions.
        with pw.CorrectionReceiver(self.queue, self.resolve) as receiver:
            return [(u.action, u.status) for u in turns.pump(receiver)]

    def test_requires_fair_outbox_bounded_limit_and_synchronous_route(self):
        async def lookup(*args):
            return None

        for bad in (-1, 3, True, 1.0, None, "1"):
            self.assertRaises(pw.WireError, pw.CorrectionTurns, self.box, self.route, limit=bad)
        for bad in (None, lookup):
            self.assertRaises(pw.WireError, pw.CorrectionTurns, self.box, bad)
        self.assertRaises(pw.WireError, pw.CorrectionTurns, self.queue, self.route)
        for policy in ("backoff", "immediate"):
            path = self.queue.path.with_name(policy)
            with pw.CorrectionOutbox.create(path, self.authorize, policy=policy) as box:
                self.assertRaises(pw.WireError, pw.CorrectionTurns, box, self.route)
        turns = pw.CorrectionTurns(self.box, self.route)
        self.assertRaises(pw.WireError, turns.pump, self.queue)

    def test_checks_all_routes_before_attempting_any_delivery(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=2)
        self.add("one")
        self.add("two", caller="ops")
        original = self.routes.pop(("ops", "two"))
        self.assertRaises(pw.WireError, self.step, turns)
        for bad in (
            None,
            {},
            replace(original, conversation="one"),
            replace(original, group="A"),
            replace(original, group="x" * 49),
            replace(original, followup=1),
        ):
            self.routes["ops", "two"] = bad
            self.assertRaises(pw.WireError, self.step, turns)
        self.assertEqual([d.status for d in self.box.items()], ["ready", "ready"])
        self.authorize.assert_not_called()

    def test_retained_route_cannot_change_between_passes(self):
        turns = pw.CorrectionTurns(self.box, self.route)
        self.add("first")
        self.add("next", followup=True)
        self.assertEqual(self.step(turns), [("first", "pending")])
        original = self.routes["qa", "next"]
        for change in (dict(group="first"), dict(followup=False)):
            self.routes["qa", "next"] = replace(original, **change)
            self.assertRaises(pw.WireError, self.step, turns)
        self.assertEqual(self.authorize.call_count, 1)
        self.routes["qa", "next"] = original
        self.assertEqual(self.step(turns), [("first", "confirmed"), ("next", "pending")])
        self.assertEqual(self.step(turns), [("next", "confirmed")])

    def test_earliest_followup_cannot_pass_its_group_or_let_another_pass_it(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=2)
        self.add("one", group="linked")
        self.add("two", group="linked", followup=True)
        self.add("three", followup=True)
        self.assertEqual(self.step(turns), [("one", "pending")])
        self.assertEqual(self.step(turns), [("one", "confirmed"), ("two", "pending")])
        self.assertEqual(self.step(turns), [("two", "confirmed"), ("three", "pending")])
        self.assertEqual(self.step(turns), [("three", "confirmed")])

    def test_failed_cleanup_preserves_route_until_the_receipt_is_collected(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=1)
        self.add("one")
        self.assertEqual(self.step(turns), [("one", "pending")])
        self.box._db.execute("""CREATE TEMP TRIGGER fail BEFORE DELETE ON outbox
            BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
        self.assertRaises(pw.WireError, self.step, turns)
        self.box._db.execute("DROP TRIGGER fail")
        original = self.routes["qa", "one"]
        self.routes["qa", "one"] = replace(original, group="other")
        self.assertRaises(pw.WireError, self.step, turns)
        self.assertEqual(self.box.pending, 1)
        self.routes["qa", "one"] = original
        self.assertEqual(self.step(turns), [("one", "confirmed")])
        self.assertEqual(self.authorize.call_count, 1)

    def test_denied_bypass_still_consumes_a_turn_after_review(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=1)
        self.add("early")
        self.add("later", followup=True)
        self.authorize.side_effect = lambda caller, key, data: key != "later"
        self.assertEqual(self.step(turns), [("later", "denied")])
        self.box.discard(caller="qa", action="later")
        self.add("last", followup=True)
        self.assertEqual(self.step(turns), [("early", "pending")])

    def test_wrong_independence_claim_cannot_replace_a_live_prerequisite_check(self):
        # The routes omit a dependency between distinct conversations. Only the
        # host knows that the release requires a recorded review.
        turns = pw.CorrectionTurns(self.box, self.route, limit=1)
        self.add("review")
        self.add("release", followup=True)

        def allowed(caller, key, data):
            return key == "review" or self.queue.status("review")["stage"] == "recorded"

        self.authorize.side_effect = allowed
        self.assertEqual(self.step(turns), [("release", "denied")])
        self.assertEqual(self.step(turns), [("review", "pending")])
        self.assertEqual(self.step(turns), [("review", "confirmed")])
        self.assertEqual(self.step(turns), [])
        self.assertEqual(self.queue.status("release"), dict(stage="short", sequence=None))
        self.assertEqual(self.box.items(), (pw.CorrectionDelivery("qa", "release", "denied"),))

    def test_sustained_arrivals_cannot_starve_older_replies(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=2)
        self.add("early")
        self.add("older")
        for i, expected in enumerate(("f0", "f1", "early", "f2", "f3", "older")):
            self.add(f"f{i}", followup=True, choice=None)
            self.assertEqual(self.step(turns)[-1], (expected, "pending"))
        for _ in range(3):
            self.step(turns)
        self.assertEqual(self.box.pending, 0)
        self.assertEqual(
            [(e["conversation"], e["selection"]) for e in self.queue.entries()],
            [
                ("f0", None),
                ("f1", None),
                ("early", "qa:4"),
                ("f2", None),
                ("f3", None),
                ("older", "qa:4"),
                ("f4", None),
                ("f5", None),
            ],
        )

    def test_denied_head_blocks_its_caller_and_group_but_other_callers_progress(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=1)
        self.add("denied", group="linked")
        self.authorize.side_effect = lambda caller, key, data: key != "denied"
        self.assertEqual(self.step(turns), [("denied", "denied")])
        self.add("second", followup=True)
        self.add("third", caller="ops", group="linked")
        self.add("fourth", caller="other")
        self.assertEqual(self.step(turns), [("fourth", "pending")])
        self.assertEqual(self.step(turns), [("fourth", "confirmed")])
        self.assertEqual(self.step(turns), [])
        self.box.discard(caller="qa", action="denied")
        self.assertCountEqual(self.step(turns), [("second", "pending"), ("third", "pending")])

    def test_live_revocation_holds_caller_until_manual_recovery_and_new_authorization(self):
        turns = pw.CorrectionTurns(self.box, self.route, limit=2)
        raw = self.add("one")
        self.host.generation += 1
        self.assertEqual(self.step(turns), [("one", "pending")])
        self.host.generation -= 1
        self.add("two", group="one", followup=True)
        self.assertEqual(self.step(turns), [("one", "uncertain")])
        self.assertEqual(self.step(turns), [])
        self.box.recover(caller="qa", action="one")
        self.authorize.return_value = False
        self.assertEqual(self.step(turns), [("one", "denied")])
        self.assertEqual(self.authorize.call_args_list, [call("qa", "one", raw)] * 2)
        self.assertEqual(self.queue.entries(), [])

    def test_busy_retries_same_action_then_rotates_successful_caller_behind_waiter(self):
        clock = Mock(return_value=1_000_000_000)
        for module in ("correction_outbox", "correction_turns"):
            self.enterContext(patch(f"premisewire.{module}.monotonic_ns", clock))
        turns = pw.CorrectionTurns(self.box, self.route, limit=1)
        self.add("stall")
        self.add("next")
        self.add("early", caller="ops")
        raw = self.add("later", caller="ops", followup=True)
        release = Event()

        def resolve(caller, key):
            if key == "stall" and not release.wait(10):
                raise TimeoutError
            return self.resolve(caller, key)

        with pw.CorrectionReceiver(self.queue, resolve, capacity=1) as receiver:
            try:
                first = turns.pump(receiver)
                self.assertEqual(
                    [(u.action, u.status) for u in first], [("stall", "pending"), ("later", "busy")]
                )
                clock.return_value += 999_999
                self.assertEqual(turns.pump(receiver), ())
            finally:
                release.set()
        clock.return_value += 1
        self.assertEqual(
            self.step(turns), [("stall", "confirmed"), ("later", "pending"), ("next", "pending")]
        )
        self.assertEqual(self.authorize.call_args_list[1:3], [call("ops", "later", raw)] * 2)
        self.assertEqual(self.step(turns)[-1], ("early", "pending"))
        self.assertEqual(self.step(turns), [("early", "confirmed")])
        self.assertEqual(
            [e["conversation"] for e in self.queue.entries()], ["stall", "later", "next", "early"]
        )
