"""Regression checks for retry accounting and stage coverage."""

import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from experiments.correction_queue import study

FROZEN = "99b146f8e4cad6741b219aba083a252266ec15d080ff78c87607b11dc38aa08f"


class QueueStudyTests(unittest.TestCase):
    def test_missing_and_extra_do_not_cancel(self):
        self.assertEqual(study.costs(Counter(a=2), {"a", "b"}), dict(entries=2, missing=1, extra=1))
        with self.assertRaises(ValueError):
            study.costs(Counter(other=1), {"a", "b"})

    def test_the_same_reply_has_two_distinct_routes_for_each_stage(self):
        actions = Counter()
        for t in study.previous.trials():
            for stage in study.STAGES:
                action = study.action(t, stage)
                raw = action.reply(action.selection)
                a, b = (study.packet(raw, key, stage) for key in ("a", "b"))
                self.assertNotEqual(a, b)
                for key, data in (("a", a), ("b", b)):
                    self.assertEqual(
                        pw.read_correction_submission(data, conversation=key, stage=stage), raw
                    )
                actions[stage, action.selection is None] += 1
        self.assertEqual(
            actions,
            {
                ("short", False): 20,
                ("short", True): 12,
                ("all", False): 24,
                ("all", True): 8,
                ("expanded", False): 24,
                ("expanded", True): 8,
            },
        )

    def test_supplementary_crossed_show_all_never_advances_the_destination(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "queue.sqlite"
        queue = pw.CorrectionQueue.create(path)
        for i, t in enumerate(study.previous.trials()):
            action = study.action(t, "expanded")
            a, b = f"left-{i}", f"right-{i}"
            for name in (a, b):
                queue.register(name, action.menu, t.before, t.request, **t.options("short"))
            for sender, recipient in [(a, b), (b, a)]:
                data = study.packet(action.more, sender, "short")
                self.assertRaises(
                    pw.WireError,
                    queue.submit,
                    data,
                    t.before,
                    t.request,
                    "all",
                    conversation=recipient,
                    stage="short",
                    **study.previous.access(t),
                )
                self.assertEqual(queue.status(recipient), dict(stage="short", sequence=None))
        self.assertEqual(queue.entries(), [])

    def test_frozen_delivery_comparison(self):
        report = study.study(storage=True)
        self.assertEqual(report["study"], FROZEN)
        self.assertEqual(report["pairs"], 96)
        all_deliveries = dict(entries=576, extra=384, missing=0)
        once = dict(entries=192, extra=0, missing=0)
        self.assertEqual(
            report["policies"],
            dict(
                raw=all_deliveries,
                routed=all_deliveries,
                worker=dict(entries=480, extra=288, missing=0),
                reply_set=dict(entries=96, extra=0, missing=96),
                conversation_set=once,
                queue=once,
            ),
        )
        self.assertEqual(
            report["checks"],
            dict(
                conflict_accepted=0,
                conflict_attempts=192,
                crossed_attempts=192,
                crossed_raw=192,
                crossed_routed=0,
                crossed_queue=0,
                early_accepted=0,
                early_attempts=64,
                stale_attempts=1152,
                stale_verified=0,
                stale_queued=0,
                inner_bytes=35334,
                routed_bytes=60998,
            ),
        )
        self.assertEqual(report["retained_bytes"], dict(menu=37696, more=8704, display=12996))
        storage = report["sqlite"]
        self.assertGreater(storage["empty"], 0)
        self.assertGreaterEqual(storage["populated"], sum(report["retained_bytes"].values()))
        self.assertEqual(storage["populated"] % storage["page_size"], 0)
