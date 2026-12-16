"""The offline collector validates source history before the receiver changes a head."""

import copy
import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.github import capture_run
from premisewire.observer import MAX_SAMPLES, RunObserver, build_feed
from premisewire.protocol import MAX_PACKET, decode
from premisewire.tracked import TrackedTurnStore
from premisewire.turns import TurnStore

_ROOT = Path(__file__).resolve().parents[1]
_A, _B = (
    decode((_ROOT / f"examples/rerun/{side}.json").read_bytes()) for side in ("before", "after")
)


def sample(
    attempt=1,
    *,
    repo="example/box",
    workflow=25,
    run=411,
    sha="a" * 40,
    job_id=None,
    name="Unit",
    step="completed",
    outcome="success",
):
    jobs = (
        []
        if step == "missing"
        else [dict(name=name, status=step, conclusion=outcome, databaseId=job_id or 100 + attempt)]
    )
    return capture_run(
        dict(
            url=f"https://github.com/{repo}/actions/runs/{run}/attempts/{attempt}",
            headSha=sha,
            workflowDatabaseId=workflow,
            databaseId=run,
            attempt=attempt,
            jobs=jobs,
            status="completed" if step == "completed" else "in_progress",
            conclusion=outcome if step == "completed" else None,
        ),
        sha,
        [name],
    )


def build(*samples):
    return build_feed(case_id="parcel", samples=list(samples))


class Collector(unittest.TestCase):
    def test_digest_covers_case_and_every_position(self):
        pins = [_A["fingerprint"], None, _A["fingerprint"], _B["fingerprint"]]
        key = canonical(["premisewire/run-feed/1", "parcel", pins]).encode()
        packet = build(_A, _A, None, None, _A, _B, _B)
        self.assertEqual(packet["samples"], [_A, None, _A, _B])
        self.assertEqual(packet["digest"], hashlib.sha256(key).hexdigest())
        other = build_feed(case_id="other", samples=packet["samples"])
        self.assertNotEqual(packet["digest"], other["digest"])
        self.assertNotEqual(packet["digest"], build(_A, _B, None, _B)["digest"])
        self.assertEqual(
            build(_A, _B)["digest"],
            "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377",
        )

    def test_rebuilds_caller_owned_captures(self):
        data = copy.deepcopy(_A)
        feed = build(data)
        data["receipt"].clear()
        self.assertEqual(feed["samples"], [_A])

    def test_valid_progress_skips_unseen_steps_and_attempts(self):
        captures = [
            sample(step="missing"),
            sample(step="queued", outcome=None),
            sample(step="in_progress", outcome=None),
            None,
            sample(),
            sample(5),
        ]
        self.assertEqual(build(*captures)["samples"], captures)

    def test_outage_does_not_reset_identity(self):
        for other in [
            sample(2, repo="another/box"),
            sample(2, workflow=28),
            sample(2, run=412),
            sample(2, sha="b" * 40),
            sample(2, name="Other"),
        ]:
            with self.subTest(other=other["fingerprint"]), self.assertRaises(WireError):
                build(sample(), None, other)

    def test_incompatible_snapshots_even_after_outage(self):
        running = sample(step="in_progress", outcome=None)
        for history in [
            [sample(2), sample(1)],
            [sample(), sample(outcome="failure")],
            [sample(), running],
            [running, sample(step="missing")],
            [running, sample(step="queued", outcome=None)],
            [running, sample(job_id=200)],
            [sample(), sample(2, job_id=101)],
            [sample(), sample(2), sample(3, job_id=101)],
        ]:
            with self.subTest(history=history), self.assertRaises(WireError):
                build(*history[:-1], None, history[-1])

    def test_requires_opening_capture_and_bounded_count(self):
        self.assertEqual(build(*([_A] * MAX_SAMPLES)), build(_A))
        for samples in [
            None,
            {},
            "a",
            [None],
            [None, _A],
            [],
            [_A] * (MAX_SAMPLES + 1),
            [_A, object()],
            [True],
            [{"format": "premisewire/github-checks/1"}],
        ]:
            with self.subTest(kind=type(samples)), self.assertRaises(WireError):
                build_feed(case_id="parcel", samples=samples)
        with self.assertRaises(WireError):
            build_feed(case_id="Bad.case", samples=[_A])


class Receiver(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "desk % #.db"
        self.store = TrackedTurnStore.create(self.path)
        self.observer = RunObserver(self.path)

    def send(self, data):
        return self.observer.apply(data, case_id="parcel", expected=data["digest"])

    def head(self):
        return RunObserver(self.path).head(case_id="parcel")

    def test_missing_delivery_then_older_prefix_and_exact_repeat(self):
        with self.assertRaisesRegex(WireError, "no observed"):
            self.head()
        first = build(_A)
        latest = build(_A, _B, None, _B)
        self.assertEqual(self.send(first)["revision"], 1)
        result = self.send(latest)
        head = dict(
            case="parcel", revision=4, fingerprint=_B["fingerprint"], digest=latest["digest"]
        )
        self.assertEqual(result, head | dict(outcome="advanced"))
        for prefix in [first, build(_A, _B), build(_A, _B, None)]:
            self.assertEqual(self.send(prefix), head | dict(outcome="delayed"))
        self.assertEqual(self.send(latest), head | dict(outcome="duplicate"))
        self.assertEqual(self.head(), head)
        self.assertEqual(
            self.store.head(case_id="parcel"),
            {k: head[k] for k in ["case", "revision", "fingerprint"]},
        )

    def test_first_delivery_can_be_a_full_prefix_ending_in_an_outage(self):
        head = self.send(build(_A, _B, None))
        self.assertEqual(head["revision"], 3)
        self.assertIsNone(head["fingerprint"])
        self.assertEqual(self.send(build(_A, _B))["outcome"], "delayed")
        self.assertIsNone(self.head()["fingerprint"])
        self.assertEqual(self.send(build(_A, _B, None, _B))["revision"], 4)

    def test_no_reconciliation_of_forks_even_if_the_final_capture_matches(self):
        self.send(build(_A, None, _B))
        before = self.head()
        for history in [(_B,), (_A, _B), (_A, _B, None, _B), (_A, None, _A), (sample(),)]:
            with self.assertRaisesRegex(WireError, "conflicting"):
                self.send(build(*history))
            self.assertEqual(self.head(), before)

    def test_digest_is_supplied_by_host_and_cannot_replace_validation(self):
        first = build(_A)
        full = build(_A, _B)
        self.send(first)
        before = self.head()
        altered = copy.deepcopy(full)
        altered["samples"][0]["receipt"]["facts"].clear()
        for feed, expected in [
            (full, first["digest"]),
            (full, True),
            (full, full["digest"].upper()),
            (full | dict(digest=first["digest"]), first["digest"]),
            (full | dict(extra=1), full["digest"]),
            (full | dict(format="wrong"), full["digest"]),
            (full | dict(case="other"), full["digest"]),
            (full | dict(samples=[_A, _A, _B]), full["digest"]),
            (altered, full["digest"]),
            (None, full["digest"]),
            (full | dict(samples=[_B, _A]), full["digest"]),
        ]:
            with self.assertRaises(WireError):
                self.observer.apply(feed, case_id="parcel", expected=expected)
            self.assertEqual(self.head(), before)

    def test_receiver_checks_authorized_but_impossible_history(self):
        packet = build(_A, _B)
        packet["samples"].reverse()
        pins = [s["fingerprint"] for s in packet["samples"]]
        packet["digest"] = hashlib.sha256(
            canonical([packet["format"], "parcel", pins]).encode()
        ).hexdigest()
        with self.assertRaisesRegex(WireError, "reversed"):
            self.send(packet)
        with self.assertRaises(WireError):
            self.store.head(case_id="parcel")

    def test_wire_requires_canonical_utf8_and_at_most_one_line_feed(self):
        packet = build(_A, _B)
        raw = canonical(packet)

        def apply(wire):
            return self.observer.apply(wire, case_id="parcel", expected=packet["digest"])

        for wire in [
            raw + "\n\n",
            raw + "\r\n",
            " " + raw,
            '{"case":"parcel",' + raw[1:],
            b"\xff",
            b"{}",
            " " * (MAX_PACKET + 1),
            "[]",
            raw.replace("815", "815.0", 1),
        ]:
            with self.assertRaises(WireError):
                apply(wire)
        self.assertEqual(apply(raw + "\n")["outcome"], "advanced")
        self.assertEqual(apply(raw.encode())["outcome"], "duplicate")

    def test_manual_and_observed_cases_cannot_take_over_each_other(self):
        self.store.publish(case_id="legacy", revision=1, fingerprint=_A["fingerprint"])
        feed = build_feed(case_id="legacy", samples=[_A, _B])
        with self.assertRaisesRegex(WireError, "manual"):
            self.observer.apply(feed, case_id="legacy", expected=feed["digest"])
        self.send(build(_A))
        with self.assertRaisesRegex(WireError, "managed"):
            self.store.publish(case_id="parcel", revision=5, fingerprint=None)
        self.assertEqual(self.head()["revision"], 1)
        self.assertEqual(
            self.store.publish(case_id="legacy", revision=2, fingerprint=None)["revision"], 2
        )
        with self.assertRaisesRegex(WireError, "manual"):
            self.observer.head(case_id="legacy")

    def test_inconsistent_database_keeps_previous_evidence(self):
        self.send(build(_A))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE observer_streams SET pins='[]'")
        with self.assertRaises(WireError):
            self.head()
        with self.assertRaises(WireError):
            self.send(build(_A, _B))
        self.assertEqual(self.store.head(case_id="parcel")["revision"], 1)

    def test_no_new_store_or_migration(self):
        path = self.root / "other.db"
        feed = build(_A)

        def publish():
            RunObserver(path).apply(feed, case_id="parcel", expected=feed["digest"])

        with self.assertRaises(WireError):
            publish()
        self.assertFalse(path.exists())
        TurnStore.create(path)
        with self.assertRaisesRegex(WireError, "v2"):
            publish()
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
