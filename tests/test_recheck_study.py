"""Verify the review workload, projected answers and offline decision counts."""

import subprocess
import sys
import unittest
from collections import Counter
from hashlib import sha256
from itertools import combinations
from unittest.mock import patch

from experiments.recheck import benchmark
from premisewire import canonical
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore


class RecheckStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.rows = cls.report["details"]
        cls.groups = cls.report["groups"]

    def test_replay_from_cli(self):
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.recheck", "--details"], timeout=60
        )
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "2a8948292f17170ca7172133ccf252b83f2d1e435debffca4195029dcb6a8e0f",
        )

    def test_one_consumed_opening_per_review_even_after_approval_is_lost(self):
        finish = TrackedTurnStore.finish
        counts = Counter()

        def record(store, *args, **kwargs):
            result = finish(store, *args, **kwargs)
            counts[kwargs["confirmed"], tuple(sorted(result["answer"]))] += 1
            return result

        with patch.object(TrackedTurnStore, "finish", record):
            self.assertEqual(benchmark(), dict(groups=self.groups))
        self.assertEqual(
            counts,
            {
                ("status", ("status",)): 36,
                ("receipt", ("receipt_current",)): 36,
                ("both", ("receipt_current", "status")): 36,
            },
        )
        self.assertEqual(len(self.rows), 108)
        for key, row in self.rows.items():
            checked = row["methods"]["checked"]
            self.assertEqual(set(checked), {"action", "reason", "changed"}, key)
            self.assertEqual(checked, row["methods"]["jobs"], key)

    def test_all_windows_against_capture_values_and_original_receipt(self):
        pairs = {case["id"]: case for case in demo_plan()["cases"]}
        counts = Counter()
        for n in range(1, 10):
            run = f"run-{n:02}"
            a, b = pairs[run + "-1"], pairs[run + "-2"]
            captures = [a["before"], a["after"], b["after"]]
            expected = [
                dict(status=c["status"], receipt_current=c["receipt"] == captures[0]["receipt"])
                for c in captures
            ]
            for start, end in combinations((1, 2, 3), 2):
                for select in ("status", "receipt", "both"):
                    row = self.rows[f"{run}-{start}{end}-{select}"]
                    self.assertEqual(
                        (row["opening"], row["target"], row["select"]), (start, end, select)
                    )
                    self.assertEqual(row["observations"], expected[:end])
                    counts[end - start, row["methods"]["checked"]["action"]] += 1
        self.assertEqual(
            counts, {(1, "ask"): 32, (1, "retain"): 22, (2, "ask"): 26, (2, "retain"): 1}
        )

    def test_another_pass_can_change_receipt_or_hide_a_failure(self):
        rerun = self.rows["run-02-23-receipt"]["methods"]
        self.assertEqual(rerun["pass"]["action"], "retain")
        self.assertEqual(rerun["checked"]["changed"], ["receipt_current"])
        self.assertEqual(self.rows["run-02-23-status"]["methods"]["checked"]["action"], "retain")
        row = self.rows["run-08-13-status"]
        self.assertEqual(
            [v["status"] for v in row["observations"]], ["supported", "refuted", "supported"]
        )
        for method in ("pass", "endpoints", "card"):
            self.assertEqual(row["methods"][method]["action"], "retain")
        self.assertEqual(
            row["methods"]["checked"], dict(action="ask", reason="changed", changed=["status"])
        )

    def test_unavailability_interrupts_only_an_open_window(self):
        for select in ("status", "receipt", "both"):
            for key, action, reason in [
                ("offline", "wait", "unavailable"),
                ("restored", "ask", "interrupted"),
                ("replaced", "ask", "interrupted"),
                ("after-recovery", "retain", "unchanged"),
            ]:
                row = self.rows[f"{key}-{select}"]
                self.assertEqual(
                    row["methods"]["checked"], dict(action=action, reason=reason, changed=[])
                )
        self.assertEqual(self.groups["outages"]["methods"]["endpoints"]["unsafe_retained"], 4)

    def test_fresh_comparison_grants_and_confirmation(self):
        for select in ("status", "receipt", "both"):
            for key, action, reason in [
                ("revoked", "deny", "denied"),
                ("missing", "ask", "unconfirmed"),
                ("mismatch", "ask", "mismatch"),
            ]:
                for choice in self.rows[f"{key}-{select}"]["methods"].values():
                    self.assertEqual(choice, dict(action=action, reason=reason, changed=[]))
            for grant in ("status", "receipt"):
                choices = self.rows[f"{grant}-only-{select}"]["methods"]
                if select != grant:
                    self.assertTrue(all(v["action"] == "deny" for v in choices.values()))
                else:
                    self.assertEqual(choices["card"]["reason"], "limited")
                    self.assertEqual(
                        choices["checked"]["action"], "retain" if select == "status" else "ask"
                    )

    def test_ordinary_replay_costs(self):
        totals = self.groups["ordinary"]["methods"]
        for method, asks, avoidable, unsafe, stale, requested, extra in [
            ("every", 81, 23, 0, 0, 0, 0),
            ("pass", 69, 18, 7, 6, 6, 0),
            ("card", 69, 18, 7, 9, 6, 8),
            ("endpoints", 56, 0, 2, 0, 0, 0),
            ("jobs", 58, 0, 0, 0, 0, 0),
            ("checked", 58, 0, 0, 0, 0, 0),
        ]:
            self.assertEqual(
                totals[method],
                dict(
                    asks=asks,
                    waits=0,
                    denials=0,
                    retained=81 - asks,
                    eligible_withheld=avoidable,
                    avoidable_asks=avoidable,
                    unsafe_retained=unsafe,
                    stale_fields=stale,
                    stale_requested=requested,
                    extra_fields=extra,
                ),
                method,
            )
        for group, reviews, grants, eligible, asks, waits, denials in [
            ("ordinary", 81, 81, 23, 58, 0, 0),
            ("outages", 12, 12, 3, 6, 3, 0),
            ("permissions", 15, 8, 1, 7, 0, 7),
        ]:
            report = self.groups[group]
            self.assertEqual(
                (report["reviews"], report["comparison_grants"], report["eligible"]),
                (reviews, grants, eligible),
            )
            self.assertEqual(report["fresh_answers"], 0)
            checked = report["methods"]["checked"]
            self.assertEqual(
                (checked["retained"], checked["asks"], checked["waits"], checked["denials"]),
                (eligible, asks, waits, denials),
            )
            self.assertEqual(checked, report["methods"]["jobs"])
