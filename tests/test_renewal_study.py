"""Compare delivery methods against the same host decisions and actual wire sizes."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.renewals import _run, benchmark
from experiments.renewals.cases import CASE, CASES, FINISHED, PASSED, START, feed
from experiments.renewals.desks import Handoff
from premisewire import WireError, canonical
from premisewire.observer import feed_delta
from premisewire.review_desk import ReviewDesk
from premisewire.run_patch import feed_patch

_CHECKED = ("full", "delta", "patch")


class RenewalStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = benchmark(details=True, compressed=True)
        cls.panel = cls.result["details"]

    def test_checked_policies_make_identical_release_decisions(self):
        self.assertEqual(len(self.panel), 11)
        self.assertEqual(
            self.result["fields"],
            [dict(id="report", field="status", revision=2, after="supported", now="unverified")],
        )
        for name, trial in self.panel.items():
            held = name in {"outage", "producer_revoked", "recipient_revoked"}
            for policy in _CHECKED:
                with self.subTest(name=name, policy=policy):
                    record = trial["methods"][policy]
                    self.assertEqual(record["outcome"], "held" if held else "renewed")
                    self.assertTrue(record["withdrawn"])
                    self.assertEqual(record["probes"], 0 if held else 2)
                    self.assertEqual(record["retries"], int(name == "lost_ack"))
                    self.assertEqual(
                        record["control_bytes"], trial["methods"]["full"]["control_bytes"]
                    )
        m = self.result["methods"]["patch"]
        self.assertEqual((m["renewed"], m["held"], m["stale"], m["withdrawn"]), (8, 3, 0, 11))

    def test_same_endpoint_can_hide_failure_outage_or_access_change(self):
        expected = {
            "finish": ("retain", "retain", ["supported"]),
            "proof": ("retain", "ask", ["supported"]),
            "recovered": ("ask", "ask", ["refuted", "supported"]),
            "restored": ("ask", "ask", ["unavailable", "supported"]),
            "producer_revoked": ("deny", "deny", ["supported"]),
            "recipient_revoked": ("deny", "deny", ["supported"]),
            "partial": ("ask", "ask", ["unknown"]),
            "failed": ("ask", "ask", ["refuted"]),
            "outage": ("wait", "wait", ["unavailable"]),
        }
        for name, (status, proof, sequence) in expected.items():
            row = self.panel[name]
            self.assertEqual((row["review"], row["proof"]), (status, proof), name)
            self.assertEqual([s["status"] for s in row["timeline"]], ["supported", *sequence], name)
            shortcut = row["methods"]["endpoint"]
            if sequence[-1] == "supported":
                self.assertEqual(shortcut["outcome"], "stale")
                self.assertEqual(shortcut["control_bytes"], 0)
            else:
                self.assertEqual(shortcut["outcome"], row["methods"]["full"]["outcome"])
        self.assertEqual(self.result["methods"]["endpoint"]["stale"], 8)

    def test_accounting_counts_missing_placeholders_separately(self):
        for policy, (size, requests, rows, repeated, missing) in {
            "full": (61270, 22, 132, 112, 2),
            "delta": (27698, 23, 50, 30, 2),
            "patch": (9870, 23, 24, 6, 0),
        }.items():
            m = self.result["methods"][policy]
            self.assertEqual(
                (m["bytes"], m["requests"], m["control_bytes"]), (size, requests, 11852)
            )
            self.assertEqual(
                (m["rows"], m["repeated_rows"], m["missing_rows"]), (rows, repeated, missing)
            )
            self.assertEqual(rows - repeated - missing, 18)
            self.assertGreater(m["zlib_bytes"], 0)
            records = [r["methods"][policy] for r in self.panel.values()]
            for field in (
                "bytes",
                "requests",
                "control_bytes",
                "zlib_bytes",
                "rows",
                "repeated_rows",
                "missing_rows",
            ):
                self.assertEqual(m[field], sum(r[field] for r in records))
        self.assertEqual(self.panel["partial"]["methods"]["patch"]["rows"], 2)
        self.assertEqual(self.panel["finish"]["methods"]["patch"]["rows"], 0)

    def test_conflicting_cache_costs_one_extra_full_feed(self):
        base, target = feed(START, PASSED), feed(START, PASSED, FINISHED)
        head = dict(case=CASE, revision=2, fingerprint=PASSED["fingerprint"], digest=base["digest"])
        for name, make in (("patch", feed_patch), ("delta", feed_delta)):
            m = self.panel["wrong_cache"]["methods"][name]
            self.assertTrue(m["fallback"])
            self.assertEqual(m["requests"], 3)
            # Two requested transfers, plus a full response to only the desk with a bad cache.
            one = len(canonical(make(target, since=head)).encode())
            self.assertEqual(m["bytes"], 2 * one + len(canonical(target).encode()))
            self.assertEqual(self.result["methods"][name]["fallback"], 1)

    def test_corrupt_packet_is_not_scored_as_a_cache_recovery(self):
        def skip_failure(*args, **kwargs):
            packet = feed_patch(*args, **kwargs)
            del packet["steps"][0]
            return packet

        target = feed(START, PASSED, *CASES["recovered"][0])
        with TemporaryDirectory() as tmp, patch("experiments.renewals.feed_patch", skip_failure):
            with self.assertRaises(WireError):
                _run(Path(tmp), "recovered", "patch", feed(START, PASSED), target)

    def test_recipient_revocation_after_preparation_still_prevents_arrival(self):
        with TemporaryDirectory() as tmp:
            trial = Handoff(Path(tmp), feed(START, PASSED))
            target = feed(START, PASSED, FINISHED)
            pins = dict(case_id=CASE, expected=target["digest"])
            for desk in (trial.source, trial.target):
                desk.observer.apply(target, **pins)
                self.assertEqual(desk.prepare(target, revoked=False), ["retain", "retain"])
            trial.retire(lost=False)
            # The same evidence is still current, but the recipient loses access
            # after checking the fields and before the new offer arrives.
            recipient = trial.target
            ReviewDesk(recipient.db).prepare(
                target,
                **pins,
                reviewer="mira",
                notes=[dict(recipient.note, version=2, grant="none")],
            )
            with self.assertRaises(WireError):
                trial.report("second")
            trial.finish(renew=False)
