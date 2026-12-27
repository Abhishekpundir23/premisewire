"""Regression checks for ordered streams, acknowledgement scoring and local dispatch."""

import multiprocessing
import unittest
from collections import Counter
from contextlib import ExitStack
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.correction_contention import runner, study, workload
from experiments.correction_frames.study import flows

FROZEN = "2ed711ec185e74d2ee3a2cdac4004ca4220fcd424defccca4124a291e0655d01"


class ContentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flows = list(flows())

    def test_short_replay_uses_all_three_methods_and_checks_restarts(self):
        self.assertEqual(study.fingerprint(), FROZEN)
        with patch.object(study, "trial", wraps=runner.trial) as run:
            report = study.study()
        self.assertEqual([c.args[:3] for c in run.call_args_list], list(study.design())[:9])
        self.assertEqual(
            report,
            dict(
                study=FROZEN,
                checks={
                    "fresh": dict(
                        entries=36, outcomes=dict(expanded=12, recorded=36), reopened=48, stale=144
                    ),
                    "shared": dict(
                        entries=9,
                        outcomes=dict(duplicate=36, expanded=3, recorded=9),
                        reopened=12,
                        stale=36,
                    ),
                    "replay": dict(entries=9, outcomes=dict(duplicate=48), reopened=12, stale=36),
                },
            ),
        )

    def test_orders_are_balanced_and_sharing_does_not_change_the_work(self):
        design = list(study.design())
        self.assertEqual(len(design), 54)
        for name in workload.WORKLOADS:
            orders = [tuple(m for w, m, i in design if i == n and w == name) for n in range(1, 7)]
            self.assertCountEqual(orders, permutations(workload.METHODS))
        schedules = []
        for name in workload.WORKLOADS:
            openings, streams = workload.schedule(name, 1, self.flows)
            self.assertEqual(len(openings), 864 if name == "fresh" else 216)
            self.assertEqual([len(s) for s in streams], [288] * 4)
            schedule = []
            for stream in streams:
                actions = [job.message for job in stream]
                self.assertEqual(len({(a.name, a.stage) for a in actions}), 288)
                self.assertEqual(
                    Counter(a.stage for a in actions), dict(short=144, all=72, expanded=72)
                )
                for index, item in enumerate(actions):
                    if item.choice == "all":
                        following = actions[index + 1]
                        self.assertEqual((following.name, following.stage), (item.name, "expanded"))
                schedule.append([(a.name[1:], a.stage, a.raw, len(a.envelope)) for a in actions])
            schedules.append(schedule)
        self.assertEqual(schedules[0], schedules[1])
        self.assertEqual(schedules[1], schedules[2])
        self.assertNotEqual(schedules[0][0], schedules[0][1])

    def test_wrong_receipt_and_extra_winner_are_rejected_even_with_one_row(self):
        _, streams = workload.schedule("shared", 1, self.flows[:1])
        item = streams[0][0].message
        route = dict(conversation=item.name, stage=item.stage)
        rows = {item.name: dict(**route, selection=item.choice, sequence=1)}
        win = dict(**route, outcome="recorded", sequence=1)
        duplicate = dict(win, outcome="duplicate")

        def check(replies, replay=False):
            return workload.check_receipts(rows, streams, [[r] for r in replies], replay)

        good = [win, duplicate, duplicate, duplicate]
        self.assertEqual(check(good), dict(recorded=1, duplicate=3))
        self.assertRaises(ValueError, check, good, True)
        self.assertRaises(ValueError, check, good[:-1])
        self.assertRaises(ValueError, check, [duplicate] * 4)
        for changed in [
            win,
            dict(duplicate, sequence=True),
            dict(duplicate, sequence=2),
            dict(duplicate, stage="all"),
            dict(duplicate, conversation="other"),
        ]:
            self.assertRaises(ValueError, check, [*good[:-1], changed])

    def test_single_writer_uses_independent_script_and_live_grant(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        openings, streams = workload.schedule("shared", 1, self.flows[:2])
        queue = workload.prepare(folder / "db", "shared", openings)
        first, second = streams[0]
        self.assertEqual(first.message.raw, second.message.raw)

        def attempt(data):
            with ExitStack() as stack:
                server, client = map(stack.enter_context, multiprocessing.Pipe())
                client.send_bytes(data)
                runner.serve(queue, {server: [first]})
                return client.recv_bytes()

        self.assertEqual(attempt(second.message.envelope), b"")
        with patch.object(type(first.case), "grant", return_value=None):
            self.assertEqual(attempt(first.message.envelope), b"")
        self.assertEqual(queue.entries(), [])
        reply = runner.decode(attempt(first.message.envelope))
        self.assertEqual(reply["outcome"], "recorded")
        with patch.object(
            type(first.case), "grant", return_value=first.case.grant(first.case.before, 2)
        ):
            self.assertEqual(attempt(first.message.envelope), b"")
        self.assertEqual(queue.entries()[0]["conversation"], first.message.name)
        self.assertEqual(len(queue.entries()), 1)

    def test_metrics_use_individual_calls_and_strict_thresholds(self):
        samples = list(range(1, 1153))
        samples[-3:] = [10_000_000, 100_000_000, 100_000_001]
        workers = [samples[i : i + 288] for i in range(0, len(samples), 288)]
        trial = dict(samples_ns=workers, elapsed_ns=1_000_000_000, cpu_ns=2304, bytes=4096)
        self.assertEqual(
            study.metrics(trial),
            dict(
                p50_ns=576,
                p95_ns=1095,
                p99_ns=1141,
                max_ns=100_000_001,
                over_10ms=2,
                over_100ms=1,
                calls_per_second=1152,
                cpu_ns_per_call=2,
                bytes=4096,
            ),
        )
        self.assertRaises(ValueError, study.metrics, dict(trial, elapsed_ns=1000))
        self.assertRaises(ValueError, study.metrics, dict(trial, samples_ns=workers[:-1]))
        runs = [
            dict(trial, workload=w, method=m, round=n, cpu_ns=1152 * n)
            for w, m, n in study.design()
        ]
        result = study.summarize(runs)["shared"]["single"]
        self.assertEqual(result["medians"]["cpu_ns_per_call"], 3.5)
        self.assertEqual(result["over_10ms"], 12)
        self.assertRaises(ValueError, study.summarize, runs[:-1])
        self.assertRaises(ValueError, study.summarize, runs[::-1])
