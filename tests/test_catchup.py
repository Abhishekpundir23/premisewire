"""An offline update must become visible as one complete ledger decision."""

import json
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from experiments.catchup.scenarios import batch
from experiments.ledger.scenarios import histories
from premisewire import WireError, canonical, ledger
from premisewire.decision_table import offer_table, prepare_table
from premisewire.ledger import MAX_CATCH_UP, ReviewLedger
from premisewire.observer import build_feed


def successor(template, prior, epoch, samples=None):
    feed = template.feed
    if samples is not None:
        feed = build_feed(case_id=feed["case"], samples=samples)
    host = deepcopy(template.host)
    host["previous"] = prior.stamp.hex()
    host["approval"].update(epoch=epoch, expected=feed["digest"])
    stamp = offer_table(lambda: host["approval"], lambda: feed, template.tables.__getitem__)
    return replace(template, host=host, stamp=stamp, feed=feed)


def row(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT * FROM review_ledgers").fetchall()


def ticket(report, name):
    return next(n["ticket"] for n in report["pending"] if n["id"] == name)


class CatchUp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = next(h.steps for h in histories() if h.key == "b1-recovered1")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "desk.sqlite"
        self.receiver = ReviewLedger(self.path)
        self.steps = deepcopy(self.sample)
        self.first, self.second, self.third, self.fourth, self.fifth = self.steps
        self.window = batch(self.steps[:4])
        self.receiver.enroll(*self.first.args())
        self.start = row(self.path)

    def reject(self, packet):
        before = row(self.path)
        with self.assertRaises(WireError):
            self.receiver.catch_up(*packet.args())
        self.assertEqual(row(self.path), before)

    def test_write_once_and_publish_only_the_final_queue(self):
        written = []
        original = ledger._write

        def write(db, key, state):
            written.append(state["epoch"])
            original(db, key, state)
            self.assertEqual(row(self.path), self.start)

        with patch.object(ledger, "_write", write):
            result = self.receiver.catch_up(*self.window.args())
            self.assertEqual(result["action"], "advanced")
            self.assertEqual(result["epoch"], 4)
            self.assertEqual(
                result["pending"][-1]["changes"][0]["observed"], ["conflict", "supported"]
            )
            self.assertEqual(
                self.receiver.catch_up(*self.window.args()), dict(result, action="duplicate")
            )
        self.assertEqual(written, [4])
        self.assertEqual(self.receiver.pending(*self.fourth.args()), dict(result, action="pending"))
        self.assertEqual(self.receiver.advance(*self.fifth.args())["action"], "advanced")
        self.reject(self.window)

    def test_prefix_projection_matches_independent_full_rebuilds(self):
        checked = outages = late_openings = 0
        for history in histories():
            final = history.steps[-1]
            case = final.feed["case"]
            samples = final.feed["samples"]
            prefixes = [
                build_feed(case_id=case, samples=samples[:i]) for i in range(1, len(samples) + 1)
            ]
            for offset, capture in enumerate(samples, 1):
                if capture is None or capture["status"] != "supported":
                    continue
                opening = dict(
                    case=case,
                    revision=offset,
                    fingerprint=capture["fingerprint"],
                    digest=prefixes[offset - 1]["digest"],
                )
                options = dict(case_id=case, opening=opening, grant="both")
                end = ledger.review_interval(final.feed, expected=final.feed["digest"], **options)
                for length in range(offset, len(samples) + 1):
                    feed = prefixes[length - 1]
                    ref = ledger.review_interval(feed, expected=feed["digest"], **options)
                    self.assertEqual(ledger._prefix_interval(end, samples, length), ref)
                    checked += 1
                    outages += int(feed["samples"][-1] is None)
                    late_openings += int(offset > 1)
        self.assertGreater(checked, 250)
        self.assertGreater(outages, 0)
        self.assertGreater(late_openings, 0)

    def test_earlier_revisions_are_checked_against_exact_prefixes(self):
        samples = self.fourth.feed["samples"]
        second = successor(self.second, self.first, 5, samples[:2])
        third = successor(self.third, second, 11, samples[:3])
        fourth = successor(self.fourth, third, 12)
        steps = (self.first, second, third, fourth)
        packet = batch(steps)
        for key, val in (("expected", fourth.feed["digest"]), ("revision", 1), ("revision", 5)):
            damaged = deepcopy(packet)
            damaged.host["history"][0][key] = val
            self.reject(damaged)
        self.reject(batch((self.first, second, fourth)))
        ref = ReviewLedger(self.root / "ref")
        ref.enroll(*self.first.args())
        for step in steps[1:]:
            expected = ref.advance(*step.args())
        self.assertEqual(self.receiver.catch_up(*packet.args()), expected)
        self.assertEqual(row(self.path), row(self.root / "ref"))

    def test_valid_stamps_for_a_different_earlier_feed_cannot_rewrite_a_prefix(self):
        samples = self.second.feed["samples"]
        old = successor(self.second, self.first, 2, samples[:3])
        self.receiver.advance(*old.args())
        for seq in (samples[:2], [samples[0], None, *samples[2:]]):
            intermediate = successor(self.third, old, 3, seq)
            final = successor(self.fourth, intermediate, 4, seq)
            self.reject(batch((old, intermediate, final)))
        self.assertEqual(self.receiver.pending(*old.args())["epoch"], 2)

    def test_broken_links_and_swapped_or_malformed_receipts(self):
        packet = self.window
        raw = packet.stamp
        for bad in (b"", raw[:-1], raw + b"\x00", raw[32:64] + raw[:32] + raw[64:], bytearray(raw)):
            self.reject(replace(packet, stamp=bad))
        for index in (0, 32, 64):
            self.reject(
                replace(packet, stamp=raw[:index] + bytes([raw[index] ^ 1]) + raw[index + 1 :])
            )
        for index in (0, 1, 2):
            damaged = deepcopy(packet)
            fields = damaged.host["history"] + [damaged.host]
            fields[index]["previous"] = "f" * 64
            self.reject(damaged)
        self.reject(batch((self.first, self.third, self.second, self.fourth)))
        self.reject(batch((self.first, self.second, self.second, self.fourth)))

    def test_history_has_no_grant_or_scope_of_its_own(self):
        for key, val in (
            ("grant", "both"),
            ("notes", []),
            ("case", "another"),
            ("opening", {}),
            ("previous", None),
            ("expected", False),
            ("epoch", True),
            ("epoch", 3),
            ("revision", False),
            ("table", dict(self.second.host["approval"]["table"], goals=["release.approved"])),
        ):
            damaged = deepcopy(self.window)
            damaged.host["history"][0][key] = val
            self.reject(damaged)
        for field in ("reviewer", "grant"):
            damaged = deepcopy(self.window)
            damaged.host["approval"][field] = "none"
            self.reject(damaged)
        self.reject(self.fourth)
        self.reject(replace(self.window, host=dict(self.window.host, history=[])))
        for cmd in ("advance", "enroll", "pending"):
            with self.assertRaises(WireError):
                getattr(self.receiver, cmd)(*self.window.args())
        with self.assertRaises(WireError):
            ReviewLedger(self.root / "missing").catch_up(*self.window.args())
        self.assertFalse((self.root / "missing").exists())

    def test_maximum_window_reuses_a_single_interval_for_identical_revisions(self):
        steps = [self.first]
        for i in range(MAX_CATCH_UP + 1):
            steps.append(successor((self.second, self.fourth)[i % 2], steps[-1], i + 2))
        self.reject(batch(steps))
        packet = batch(steps[:-1])
        with patch.object(ledger, "review_interval", wraps=ledger.review_interval) as check:
            result = self.receiver.catch_up(*packet.args())
        self.assertEqual(check.call_count, 1)
        self.assertEqual(result["epoch"], 33)
        self.assertEqual(result["pending"][-1]["updates"], 32)
        self.assertEqual(result["pending"][-1]["changes"][0]["observed"], ["conflict", "supported"])

    def test_late_corruption_in_a_table_fails_before_opening_the_database(self):
        authority, feed, load, stamps = self.window.args()
        tables = {}
        for step in self.steps[1:4]:
            binding = step.host["approval"]["table"]
            pin = binding["artifact"]
            tables[pin] = prepare_table(load(pin), binding)
        bad = dict(tables)
        bad[pin] = next(iter(tables.values()))
        with patch.object(ledger.sqlite3, "connect", side_effect=AssertionError("opened SQLite")):
            with self.assertRaises(WireError):
                self.receiver.catch_up(authority, feed, bad.__getitem__, stamps)
            with self.assertRaises(WireError):
                self.receiver.catch_up(authority, feed, tables.__getitem__, lambda: b"")
        self.assertEqual(row(self.path), self.start)
        self.assertEqual(
            self.receiver.catch_up(authority, feed, tables.__getitem__, stamps)["action"],
            "advanced",
        )

    def test_every_authority_check_denies_without_disclosing_partial_results(self):
        # Start, feed, three table loads, stamp load, lock, pre-commit and return.
        for index in range(9):
            path = self.root / f"gate{index}.db"
            db = ReviewLedger(path)
            db.enroll(*self.first.args())
            authority = Mock(side_effect=[self.window.host] * index + [{"grant": "none"}])
            self.assertEqual(db.catch_up(authority, *self.window.args()[1:]), {"action": "deny"})
            self.assertEqual(authority.call_count, index + 1)
            if index < 8:
                self.assertEqual(row(path), self.start)
            self.assertEqual(
                db.catch_up(*self.window.args())["action"],
                "duplicate" if index == 8 else "advanced",
            )
        no_read = Mock(side_effect=AssertionError("unauthorized read"))
        self.assertEqual(
            self.receiver.catch_up(lambda: {"grant": "none"}, no_read, no_read, no_read),
            {"action": "deny"},
        )

    def test_mutating_the_live_schedule_is_detected_and_input_is_owned(self):
        host, feed, load, stamps = self.window.args()

        def change(pin):
            host()["history"][0]["table"]["rego"] = "1" * 64
            return b"damaged"

        self.assertEqual(self.receiver.catch_up(host, feed, change, stamps), {"action": "deny"})
        self.assertEqual(row(self.path), self.start)
        fresh = batch(self.steps[:4])

        def after_feed(pin):
            fresh.feed["samples"].clear()
            return load(pin)

        result = self.receiver.catch_up(lambda: fresh.host, lambda: fresh.feed, after_feed, stamps)
        self.assertEqual(result["epoch"], 4)

    def test_acknowledgment_during_verification_survives_catch_up(self):
        first = self.receiver.advance(*self.second.args())
        receipt = ticket(first, "citation")
        packet = batch(self.steps[1:])
        started, go = Event(), Event()

        def pause():
            started.set()
            if not go.wait(10):
                raise RuntimeError("competing acknowledgment stalled")
            return packet.stamp

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.receiver.catch_up, *packet.args()[:3], pause)
            try:
                self.assertTrue(started.wait(10))
                ack = ReviewLedger(self.path).acknowledge("citation", receipt, *self.second.args())
                self.assertEqual(ack["action"], "acknowledged")
            finally:
                go.set()
            result = future.result(timeout=10)
        self.assertNotIn("citation", [n["id"] for n in result["pending"]])
        with self.assertRaises(WireError):
            self.receiver.acknowledge("citation", receipt, *self.second.args())
        self.assertEqual(self.receiver.pending(*self.fifth.args()), dict(result, action="pending"))

    def test_concurrent_delivery_and_retry_do_not_clear_a_new_acknowledgment(self):
        def catch(_):
            return ReviewLedger(self.path).catch_up(*self.window.args())

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(catch, range(6)))
        self.assertCountEqual([r["action"] for r in results], ["advanced"] + ["duplicate"] * 5)
        self.assertTrue(all(r["pending"] == results[0]["pending"] for r in results))
        after = self.receiver.acknowledge(
            "review", ticket(results[0], "review"), *self.fourth.args()
        )
        self.assertEqual(catch(0), dict(after, action="duplicate"))
        self.reject(replace(self.window, stamp=self.window.stamp[:-1]))

    def test_reject_overlap_and_require_a_window_starting_at_the_actual_head(self):
        self.receiver.advance(*self.second.args())
        self.reject(self.window)
        suffix = batch(self.steps[1:4])
        self.assertEqual(self.receiver.catch_up(*suffix.args())["action"], "advanced")

    def test_cli_accepts_ordered_stamps_and_withholds_everything_on_denial(self):
        for pin, raw in self.window.tables.items():
            (self.root / f"{pin}.pwt").write_bytes(raw)
        host = self.root / "authority"
        host.write_text(canonical(self.window.host))
        feed = self.root / "feed"
        feed.write_text(canonical(self.window.feed))

        def invoke(code, data, *opts, reviewer="release-desk"):
            cmd = [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "ledger",
                "catch-up",
                feed,
                "--case",
                self.window.feed["case"],
                "--ledger",
                self.path,
                "--stamp",
                "-",
                "--authority",
                host,
                "--rules",
                self.root,
                "--reviewer",
                reviewer,
                *opts,
            ]
            proc = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, code, proc.stderr)
            if code == 2:
                self.assertFalse(proc.stdout)
                return
            result = json.loads(proc.stdout)
            self.assertEqual(proc.stdout, (canonical(result) + "\n").encode())
            return result

        data = self.window.stamp
        for bad in (data[:32], data + b"\n", data * 12):
            invoke(2, bad)
        invoke(2, data, "--ticket", "a" * 64, "--note", "review")
        self.assertEqual(invoke(1, b"", reviewer="other"), {"action": "deny"})
        self.assertEqual(row(self.path), self.start)
        self.assertEqual(invoke(0, data)["action"], "advanced")
        self.assertEqual(invoke(0, data)["action"], "duplicate")
