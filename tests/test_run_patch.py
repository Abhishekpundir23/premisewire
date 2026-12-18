"""Exact reconstruction and publication boundaries for changed-job transfers."""

import copy
import itertools
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch as instrument

from premisewire import WireError, canonical, github
from premisewire.observer import MAX_SAMPLES, NeedFullFeed, RunObserver, feed_delta, restore_feed
from premisewire.pilot_demo import _capture
from premisewire.protocol import MAX_PACKET
from premisewire.run_patch import feed_patch, inspect_patch, restore_patch
from premisewire.tracked import TrackedTurnStore

if __package__:
    from .test_feed_delta import CASE, digest, head
    from .test_observer import build
else:
    from test_feed_delta import CASE, digest, head
    from test_observer import build


def capture(attempt, first="success", second="success", extra="success"):
    return _capture(350, "a" * 40, 87, attempt, first, second, extra)


BUSY = capture(1, second="queued")
READY = capture(1, second="in_progress")
ALL = capture(1, extra="in_progress")
DONE = capture(1)
FAILED = capture(2, second="failure")
RECOVERED = capture(3)
PARTIAL = capture(5, first="-")


def options(base, target):
    return dict(base=base, case_id=CASE, expected=target["digest"])


class RunPatch(unittest.TestCase):
    def setUp(self):
        self.base = build(READY)
        self.target = build(READY, ALL, DONE, FAILED, None, RECOVERED, PARTIAL)
        self.opts = options(self.base, self.target)
        self.patch = feed_patch(self.target, since=head(self.base))

    def test_minimal_rows_and_reset_on_rerun(self):
        self.assertEqual(set(self.patch), {"case", "digest", "base", "offset", "steps", "format"})
        self.assertEqual(self.patch["format"], "premisewire/run-patch/1")
        self.assertEqual(self.patch["base"], self.base["digest"])
        self.assertEqual(self.patch["offset"], 1)
        steps = self.patch["steps"]
        self.assertEqual(
            steps[0],
            dict(
                attempt=1,
                status="in_progress",
                conclusion=None,
                rows=[[1, 35011, "completed", "success"]],
            ),
        )
        self.assertEqual(
            steps[1], dict(attempt=1, status="completed", conclusion="success", rows=[])
        )
        self.assertEqual(
            steps[2]["rows"],
            [[0, 35020, "completed", "success"], [1, 35021, "completed", "failure"]],
        )
        self.assertIsNone(steps[3])
        self.assertEqual(steps[-1]["rows"], [[1, 35051, "completed", "success"]])
        restored = restore_patch(canonical(self.patch).encode() + b"\n", **self.opts)
        self.assertEqual(restored, self.target)
        self.assertEqual(restored["samples"][-1]["status"], "unknown")
        self.assertLess(
            len(canonical(self.patch)),
            len(canonical(feed_delta(self.target, since=head(self.base)))),
        )
        for private in ["35010", "Build", "Tests", "snapshot", "receipt", "fingerprint"]:
            self.assertNotIn(private, canonical(self.patch["steps"]))

    def test_inspection_compares_adjacent_evidence_and_reports_skipped_attempts(self):
        base = build(BUSY)
        target = build(BUSY, READY, ALL, DONE, None, DONE, capture(2), capture(5))
        patch = feed_patch(target, since=head(base))
        summary = inspect_patch(patch, **options(base, target))
        self.assertEqual(summary["format"], "premisewire/run-impact/1")
        self.assertEqual((summary["offset"], summary["revision"]), (1, 8))
        rows = summary["events"]
        self.assertEqual(
            [r["kind"] for r in rows],
            ["jobs", "verdict", "workflow", "outage", "replay", "proof", "proof"],
        )
        self.assertEqual(rows[3], dict(kind="outage", revision=5))
        self.assertTrue(rows[4]["after_outage"])
        self.assertFalse(rows[5]["receipt_current"])
        self.assertTrue(rows[0]["receipt_current"])
        self.assertEqual(rows[0]["jobs"], ["Tests"])
        self.assertEqual(rows[1]["after"], "supported")
        self.assertEqual(rows[2]["jobs"], [])
        self.assertEqual(rows[6]["skipped_attempts"], 2)

    def test_fail_then_recover_never_collapses_to_one_approval(self):
        base = build(DONE)
        target = build(DONE, FAILED, RECOVERED)
        packet = feed_patch(target, since=head(base))
        events = inspect_patch(packet, **options(base, target))["events"]
        self.assertEqual(
            [(e["before"], e["after"]) for e in events],
            [("supported", "refuted"), ("refuted", "supported")],
        )
        with self.assertRaises(WireError):
            inspect_patch(packet | dict(steps=packet["steps"][1:]), **options(base, target))

    def test_every_offset_including_outages_and_a_cache_ahead_of_target(self):
        history = [BUSY, None, BUSY, READY, ALL, DONE, None, PARTIAL]
        feeds = [build(*history[:n]) for n in range(1, len(history) + 1)]
        for n, target in enumerate(feeds):
            for off, prior in enumerate(feeds[: n + 1]):
                message = feed_patch(canonical(target), since=head(prior))
                self.assertEqual(len(message["steps"]), n - off)
                for cache in [prior, feeds[-1]]:
                    self.assertEqual(restore_patch(message, **options(cache, target)), target)
        self.assertEqual(inspect_patch(message, **options(prior, target))["events"], [])

    def test_every_two_job_partial_rerun(self):
        base = build(DONE)
        states = [
            "-",
            "queued",
            "in_progress",
            "success",
            "failure",
            "timed_out",
            "cancelled",
            "skipped",
        ]
        for left, right in itertools.product(states, repeat=2):
            target = build(DONE, capture(2, left, right))
            packet = feed_patch(target, since=head(base))
            self.assertEqual(len(packet["steps"][0]["rows"]), 2 - (left == "-") - (right == "-"))
            self.assertEqual(restore_patch(packet, **options(base, target)), target)

    def test_each_available_capture_is_rebuilt_once_per_transfer(self):
        base = build(READY, ALL, DONE, FAILED, None)
        opts = options(base, self.target)
        for send, receive in ((feed_delta, restore_feed), (feed_patch, restore_patch)):
            packet = send(self.target, since=head(base))
            with instrument.object(github, "_capture", wraps=github._capture) as rebuild:
                self.assertEqual(receive(packet, **opts), self.target)
                self.assertEqual(rebuild.call_count, 6)
                altered = copy.deepcopy(base)
                altered["samples"][0]["receipt"].clear()
                with self.assertRaises(WireError):
                    receive(packet, **(opts | dict(base=altered)))

    def test_no_mutation_or_reference_sharing(self):
        original = copy.deepcopy(self.patch)
        result = restore_patch(self.patch, **self.opts)
        result["samples"][0]["jobs"].clear()
        result["samples"][1]["receipt"].clear()
        self.assertEqual(self.base, build(READY))
        self.assertEqual(self.patch, original)
        self.assertEqual(restore_patch(self.patch, **self.opts), self.target)

    def test_bounds_and_noncanonical_wire(self):
        text = canonical(self.patch)
        for message in [
            text + "\n\n",
            text + " ",
            text.replace('{"base":', '{"base":"bad","base":'),
            text.replace('"offset":1', '"offset":1.0'),
            b"\xff",
            " " * (MAX_PACKET + 1),
            self.patch | dict(steps=[None] * MAX_SAMPLES),
            self.patch | dict(offset=True),
            self.patch | dict(case="other"),
            self.patch | dict(format="premisewire/run-delta/1"),
            self.patch | dict(digest="f" * 64),
            self.patch | dict(samples=[]),
            self.patch | dict(steps={}),
        ]:
            with self.assertRaises(WireError):
                restore_patch(message, **self.opts)

    def test_invalid_steps_including_equivalent_encodings(self):
        step = self.patch["steps"][0]
        changed = step["rows"][0]
        redundant = [0, 35010, "completed", "success"]
        malformed = [
            [],
            True,
            {},
            None,
            step | dict(extra=[]),
            step | dict(attempt=True),
            step | dict(status={}),
            step | dict(conclusion=""),
            step | dict(rows=True),
        ]
        for rows in [
            [redundant, changed],
            [changed, changed],
            [changed, redundant],
            [True],
            [changed + ["extra"]],
            [],
            [[1, 35011, "completed", None]],
            [[1, None, "missing", None]],
        ]:
            malformed.append(step | dict(rows=rows))
        for index, values in enumerate(
            [
                [-1, 2, True, 1.0, None, []],
                [None, True, 0, 2**53, "35011"],
                [None, True, "missing", []],
                ["", False, {}, 1],
            ]
        ):
            for value in values:
                row = changed.copy()
                row[index] = value
                malformed.append(step | dict(rows=[row]))
        for bad in malformed:
            with self.subTest(bad=bad), self.assertRaises(WireError):
                restore_patch(self.patch | dict(steps=[bad, *self.patch["steps"][1:]]), **self.opts)

    def test_non_adjacent_attempt_id_reuse_even_with_matching_digest(self):
        # The proposed third capture is valid alone but recycles job IDs from attempt one.
        from premisewire.github import capture_run

        bad = capture_run(
            dict(
                databaseId=350,
                workflowDatabaseId=87,
                attempt=3,
                headSha="a" * 40,
                status="completed",
                conclusion="success",
                url="https://github.com/example/paintbox/actions/runs/350/attempts/3",
                jobs=[
                    dict(name="Build", databaseId=35010, status="completed", conclusion="success")
                ],
            ),
            "a" * 40,
            ["Build", "Tests"],
        )
        base = build(DONE, FAILED, None)
        target = build(DONE, FAILED, None, RECOVERED)
        packet = feed_patch(target, since=head(base))
        packet["steps"][0]["rows"] = [[0, 35010, "completed", "success"]]
        packet["digest"] = digest([DONE, FAILED, None, bad])
        with self.assertRaisesRegex(WireError, "reused"):
            restore_patch(packet, **options(base, packet))

    def test_missing_cache_fork_and_invalid_acknowledgement_are_distinct(self):
        target = build(READY, ALL, DONE)
        packet = feed_patch(target, since=head(build(READY, ALL)))
        for cache in [None, self.base]:
            with self.assertRaises(NeedFullFeed):
                restore_patch(packet, **options(cache, target))
        for bad in [build(READY, DONE), build(READY, ALL, None, DONE)]:
            with self.assertRaises(WireError) as error:
                restore_patch(packet, **options(bad, target))
            self.assertNotIsInstance(error.exception, NeedFullFeed)
        for bad in [
            None,
            head(self.base) | dict(revision=True),
            head(self.base) | dict(fingerprint=None),
            head(build(DONE)),
        ]:
            with self.assertRaises(WireError):
                feed_patch(target, since=bad)

    def test_canonical_suffix_including_empty_renewal_and_outage(self):
        for base in [build(DONE), build(DONE, None)]:
            patch = feed_patch(base, since=head(base))
            self.assertEqual(patch["steps"], [])
            duplicate = (
                None
                if base["samples"][-1] is None
                else dict(attempt=1, status="completed", conclusion="success", rows=[])
            )
            with self.assertRaises(WireError):
                restore_patch(patch | dict(steps=[duplicate]), **options(base, base))


class Publication(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "desk.db"
        TrackedTurnStore.create(path)
        self.observer = RunObserver(path)
        self.base = build(DONE)
        self.target = build(DONE, FAILED, RECOVERED)
        self.patch = feed_patch(self.target, since=head(self.base))
        self.opts = options(self.base, self.target)

    def publish(self):
        self.observer.apply(self.base, case_id=CASE, expected=self.base["digest"])

    def test_cache_alone_cannot_advance_storage_or_mutate_after_invalid_patch(self):
        with self.assertRaises(NeedFullFeed):
            self.observer.apply_patch(self.patch, **self.opts)
        with self.assertRaises(WireError):
            self.observer.head(case_id=CASE)
        self.publish()
        with self.assertRaises(WireError):
            self.observer.apply_patch(self.patch | dict(steps=[]), **self.opts)
        self.assertEqual(self.observer.head(case_id=CASE), head(self.base))

    def test_duplicate_and_delayed_are_idempotent(self):
        self.publish()
        for outcome in ["advanced", "duplicate"]:
            self.assertEqual(
                self.observer.apply_patch(self.patch, **self.opts),
                head(self.target) | dict(outcome=outcome),
            )
        shorter = build(DONE, FAILED)
        delayed = feed_patch(shorter, since=head(self.base))
        self.assertEqual(
            self.observer.apply_patch(delayed, **options(self.base, shorter)),
            head(self.target) | dict(outcome="delayed"),
        )

    def test_two_conflicting_workers_commit_only_one_history(self):
        self.publish()
        other = build(DONE, capture(2))
        gate = Barrier(2)

        def compete(target):
            patch = feed_patch(target, since=head(self.base))
            gate.wait(timeout=10)
            try:
                return self.observer.apply_patch(patch, **options(self.base, target))
            except WireError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, [self.target, other]))
        (winner,) = [result for result in results if result is not None]
        self.assertEqual(winner["outcome"], "advanced")
        self.assertEqual(winner, self.observer.head(case_id=CASE) | dict(outcome="advanced"))
