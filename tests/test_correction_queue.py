"""Correction queue invariants across registration, stage changes and retries."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from examples.correction_choices_demo import REQUEST, journal
from examples.correction_expansion_demo import Reader, encode


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "a ? queue #1.sqlite"
        self.queue = pw.CorrectionQueue.create(self.path)
        self.host = Reader()
        self.inputs = self.host.current, REQUEST
        self.access = self.host.access
        self.short = dict(self.access, view="short")
        self.menu = encode(pw.correction_choices(*self.inputs, **self.short))
        self.full = encode(pw.correction_choices(*self.inputs, view="all", **self.access))
        self.more = encode(
            pw.answer_correction_choices(self.menu, *self.inputs, "all", **self.short)
        )
        self.original = self.menu, self.more, *self.inputs
        self.display = encode(pw.expand_correction_choices(*self.original, **self.access))

    def register(self, name="test", view="short"):
        return self.queue.register(
            name,
            self.menu if view == "short" else self.full,
            *self.inputs,
            view=view,
            **self.access,
        )

    def action(self, choice, *, name="test", stage="short"):
        if stage == "expanded":
            reply = pw.answer_expanded_choices(self.display, *self.original, choice, **self.access)
        else:
            data = self.full if stage == "all" else self.menu
            reply = pw.answer_correction_choices(
                data, *self.inputs, choice, view=stage, **self.access
            )
        route = dict(conversation=name, stage=stage)
        return encode(pw.correction_submission(encode(reply), **route))

    def deliver(self, choice, name="test", stage="short"):
        return self.queue.submit(
            self.action(choice, name=name, stage=stage),
            *self.inputs,
            choice,
            conversation=name,
            stage=stage,
            **self.access,
        )

    def test_reopen_only_the_original_database(self):
        for path in (None, {}, ":memory:", "", self.path.parent, self.path.parent / "absent"):
            self.assertRaises(pw.WireError, pw.CorrectionQueue, path)
        self.assertFalse((self.path.parent / "absent").exists())
        for path in (None, "", ":memory:", self.path):
            self.assertRaises(pw.WireError, pw.CorrectionQueue.create, path)
        self.register()
        other = self.path.with_name("other.db")
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE unrelated(id)")
        before = other.read_bytes()
        self.assertRaises(pw.WireError, pw.CorrectionQueue.create, other)
        self.assertRaises(pw.WireError, pw.CorrectionQueue, other)
        self.assertEqual(other.read_bytes(), before)
        self.path.rename(self.path.with_name("original.db"))
        self.assertRaises(pw.WireError, self.queue.entries)
        self.assertFalse(self.path.exists())
        new = pw.CorrectionQueue.create(self.path)
        self.assertRaises(pw.WireError, self.queue.entries)
        self.assertRaises(pw.WireError, self.register)
        self.assertRaises(pw.WireError, new.status, "test")

    def test_invalid_and_repeated_registrations_never_reset_state(self):
        self.assertRaises(
            pw.WireError, self.queue.register, "test", self.menu + b" ", *self.inputs, **self.short
        )
        self.assertRaises(pw.WireError, self.queue.status, "test")
        self.assertRaises(pw.WireError, self.deliver, None)
        for bad in ("", "a" * 49, "1q", "A", "a.b", None, False, {}):
            self.assertRaises(pw.WireError, self.register, bad)
            self.assertRaises(pw.WireError, self.queue.status, bad)
        self.assertIsNone(self.register())
        self.assertRaises(pw.WireError, self.register, view="all")
        for stage in ("short", "expanded", "recorded"):
            self.assertIsNone(self.register())
            self.assertEqual(self.queue.status("test")["stage"], stage)
            self.assertRaises(pw.WireError, self.register, view="all")
            if stage == "short":
                self.deliver("all")
            elif stage == "expanded":
                self.deliver(None, stage="expanded")
        self.assertEqual(
            self.queue.entries(),
            [dict(conversation="test", stage="expanded", selection=None, sequence=1)],
        )

    def test_retries_still_require_live_permission_and_exact_inputs(self):
        self.register()
        show = self.action("all")
        final = self.action("qa:4", stage="expanded")
        before = self.host.current.update()
        self.deliver("all")
        self.deliver("qa:4", stage="expanded")
        grant = self.host.latest()
        corrected = journal(withdrawn=True)
        for stage, choice, data in (("short", "all", show), ("expanded", "qa:4", final)):
            route = dict(conversation="test", stage=stage, writer="qa")
            for log, request, latest in [
                (*self.inputs, lambda: None),
                (*self.inputs, lambda: dict(grant, generation=2)),
                (*self.inputs, lambda: dict(grant, scope="other")),
                (corrected, REQUEST, lambda: dict(grant, pin=corrected.pin)),
                (self.inputs[0], REQUEST + " ", grant.copy),
                (
                    *self.inputs,
                    Mock(
                        side_effect=[
                            grant,
                            grant,
                            dict(grant, generation=2),
                            dict(grant, generation=2),
                        ]
                    ),
                ),
            ]:
                self.assertRaises(
                    pw.WireError,
                    self.queue.submit,
                    data,
                    log,
                    request,
                    choice,
                    **route,
                    latest=latest,
                )
            reader = Mock(return_value=grant)
            result = self.queue.submit(data, *self.inputs, choice, **route, latest=reader)
            self.assertEqual(reader.call_count, 4)
            self.assertEqual(result["outcome"], "duplicate")
            self.assertEqual(result["sequence"], None if stage == "short" else 1)
        self.assertEqual(self.queue.status("test"), dict(stage="recorded", sequence=1))
        self.assertEqual(len(self.queue.entries()), 1)
        self.assertEqual(self.host.current.update(), before)

    def test_conflict_after_a_direct_choice_does_not_expand(self):
        self.register()
        recorded = self.deliver(None)
        self.assertRaises(pw.WireError, self.deliver, "all")
        self.assertRaises(pw.WireError, self.deliver, "qa:5")
        self.assertRaises(pw.WireError, self.deliver, None, stage="expanded")
        self.assertEqual(self.deliver(None), dict(recorded, outcome="duplicate"))
        self.assertEqual(self.queue.entries()[0]["selection"], None)

    def test_action_source_and_menu_checked_before_recording(self):
        self.register()
        self.register("second")
        reader = Mock(return_value=self.host.latest())
        for packet, choice in (
            (self.action(None, name="second"), None),
            (self.action("qa:4"), None),
            (self.action("all"), "qa:4"),
            (self.action(None), "all"),
            (self.action("all"), False),
            (self.action(None, stage="all"), None),
            (self.action(None, stage="expanded"), None),
        ):
            self.assertRaises(
                pw.WireError,
                self.queue.submit,
                packet,
                *self.inputs,
                choice,
                conversation="test",
                stage="short",
                writer="qa",
                latest=reader,
            )
        reader.assert_not_called()
        self.assertRaises(pw.WireError, self.deliver, None, stage="expanded")
        # A valid full-view reply with a changed route passes the envelope shape check only.
        raw = encode(
            pw.answer_correction_choices(self.full, *self.inputs, None, view="all", **self.access)
        )
        route = dict(conversation="test", stage="short")
        wrong = encode(pw.correction_submission(raw, **route))
        self.assertRaises(
            pw.WireError, self.queue.submit, wrong, *self.inputs, None, **route, **self.access
        )
        self.assertEqual(self.queue.entries(), [])
        self.assertEqual(self.queue.status("test"), dict(stage="short", sequence=None))

    def test_permission_failure_rolls_back_and_can_be_retried(self):
        self.register()
        action = self.action("all")
        grant = self.host.latest()
        for step in range(4):
            read = Mock(side_effect=[grant] * step + [RuntimeError(REQUEST)])
            with self.assertRaises(pw.WireError) as error:
                self.queue.submit(
                    action,
                    *self.inputs,
                    "all",
                    conversation="test",
                    stage="short",
                    writer="qa",
                    latest=read,
                )
            self.assertNotIn(REQUEST, str(error.exception))
            self.assertEqual(read.call_count, step + 1)
            self.assertEqual(self.queue.status("test")["stage"], "short")
        self.assertEqual(self.deliver("all")["outcome"], "expanded")
        self.assertRaises(pw.WireError, self.deliver, "qa:4")
        self.assertEqual(self.deliver(None, stage="expanded")["sequence"], 1)

    def test_read_page_bounds_and_no_free_text_in_database(self):
        for bad in (-1, False, 1.0, "1", None, 2**53):
            self.assertRaises(pw.WireError, self.queue.entries, after=bad)
        for bad in (0, 101, False, 1.0, "1", None):
            self.assertRaises(pw.WireError, self.queue.entries, limit=bad)
        for name in ("last", "first", "middle"):
            self.register(name, view="all")
        for name in ("first", "middle", "last"):
            self.deliver("qa:2", name, stage="all")
        rows = self.queue.entries()
        self.assertEqual([r["conversation"] for r in rows], ["first", "middle", "last"])
        self.assertEqual(self.queue.entries(limit=1), rows[:1])
        self.assertEqual(self.queue.entries(after=1, limit=2), rows[1:])
        self.assertEqual(self.queue.entries(after=3), [])
        self.assertEqual(self.queue.entries(after=2**53 - 1), [])
        rows[0]["selection"] = None
        self.assertEqual(self.queue.entries()[0]["selection"], "qa:2")
        for value in (REQUEST, "East dawn map export passed.", "east.dawn"):
            self.assertNotIn(value.encode(), self.path.read_bytes())
