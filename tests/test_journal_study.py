"""Check that continuity, disclosure and retry counts cover the same fixture histories."""

import unittest
from collections import Counter
from hashlib import sha256

from experiments.changes.scenarios import cases
from experiments.journal import study
from experiments.journal.timing import METHODS, _plans, _sweep
from experiments.visibility.reference import Reference
from premisewire import canonical


class JournalStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = list(cases())
        cls.result = study(details=True)
        cls.counts = cls.result["counts"]
        cls.rows = cls.result["rows"]

    def test_all_original_partitions_and_proper_cuts(self):
        keys = {(r["case"], tuple(r["groups"]), r["cut"]) for r in self.rows}
        self.assertEqual(len(keys), len(self.rows))
        histories = 0
        cuts = Counter()
        for case, _, events, _, _ in self.fixtures:
            n = len(events)
            histories += 2 ** (n - 1)
            # Fix one split after event i. The remaining n-2 splits are unrestricted.
            for i in range(1, n):
                cuts[case, i] = 2 ** (n - 2)
        observed = Counter((key, sum(parts[:cut])) for key, parts, cut in keys)
        self.assertEqual(observed, cuts)
        self.assertEqual(histories, self.counts["histories"])
        self.assertEqual((len(self.fixtures), histories, len(keys)), (60, 445, 737))
        self.assertEqual(self.counts["new_commits"], sum(len(g) - i for _, g, i in keys))

    def test_charge_the_target_and_actual_cache_cost(self):
        events_by_name = {name: events for name, _, events, _, _ in self.fixtures}
        totals = Counter()
        for row in self.rows:
            events = events_by_name[row["case"]]
            split = sum(row["groups"][: row["cut"]])
            old, new = events[:split], events[split:]
            b = row["bytes"]
            totals.update(b)
            old_bytes = sum(len(e.evidence.encode()) for e in old)
            new_bytes = sum(len(e.evidence.encode()) for e in new)
            self.assertEqual((b["old_text"], b["new_text"]), (old_bytes, new_bytes))
            self.assertEqual(b["cached"], 4 + 32 + 32 + len(new))
            self.assertEqual(b["delta"], b["cached"] + 4 * len(new) + new_bytes)
            self.assertEqual(b["full"], b["delta"] + 5 * len(old) + old_bytes)
            # PWB1 writer entries carry a 32-byte previous tip for nonempty prefixes.
            header = 69 + 5 * len({e.agent for e in events})
            self.assertEqual(
                b["with_fill"], b["cached"] + header + 4 * len(events) + old_bytes + new_bytes
            )
            self.assertEqual(
                b["with_refresh"], b["delta"] + header + 32 * len({e.agent for e in old})
            )
        self.assertEqual(totals, self.result["bytes"])
        self.assertEqual(self.counts["cached_larger_than_log"], 108)
        self.assertEqual(self.counts["delta_larger_than_log"], 698)

    def test_empty_and_regrouped_pins_gap_and_cache_rejections(self):
        self.assertEqual(self.counts["wrong_receiver"], 445)
        regrouped = sum(sum(r["groups"][: r["cut"]]) >= 2 for r in self.rows)
        self.assertEqual(self.counts["regrouped_openings"], regrouped)
        for key in (
            "lost_cut_rejected",
            "gap_as_complete_rejected",
            "complete_as_gap_rejected",
            "guessed_merge_rejected",
            "incomplete_cache",
        ):
            self.assertEqual(self.counts[key], len(self.rows))
        self.assertEqual(sum(r["gap_unknowns"] for r in self.rows), 1489)
        self.assertEqual(self.counts["gap_unknowns"], 1489)

    def test_reopened_reviewers_retry_the_last_group_only(self):
        retry = Counter()
        for _, _, events, _, _ in self.fixtures:
            tail = events[-1:] if len(events) % 2 else events[-2:]
            retry.update(
                updates=2,
                retries=2,
                rejected_truncations=4,
                saved_openings=2 * int(len(events) > len(tail)),
                delta_retry_bytes=36 + sum(5 + len(e.evidence.encode()) for e in tail),
                cached_retry_bytes=36 + len(tail),
            )
        self.assertEqual(retry, self.result["recovery"])

    def test_single_update_is_constant_size_but_unicode_costs_real_bytes(self):
        runs = self.result["growth"]
        self.assertEqual({r["events"] for r in runs if r["new_events"] == 1}, {2, 16, 2048})
        for row in runs:
            b = row["bytes"]
            self.assertEqual(b["delta"], 68 + row["new_events"] * (5 + row["bytes_per_text"]))
            self.assertEqual(b["cached"], 68 + row["new_events"])
        self.assertEqual(max(r["bytes_per_text"] for r in runs), 384)

    def test_timing_checks_application_and_reconstructed_reports(self):
        plan = next(_plans(Reference(self.fixtures[0])))
        results = _sweep([plan], 0)
        self.assertEqual(set(results["total_ns"]), set(METHODS))
        self.assertEqual(set(results["receive_ns"]), set(METHODS) - {"application"})
        methods, pin, report, log = plan
        with self.assertRaisesRegex(ValueError, "timed history"):
            _sweep([(methods, pin, dict(report, events=-1), log)], 1)
        with self.assertRaisesRegex(ValueError, "application log"):
            _sweep([(methods, pin, report, [])], 0)

    def test_detail_replay_is_stable(self):
        payload = (canonical(self.result) + "\n").encode()
        self.assertEqual(
            sha256(payload).hexdigest(),
            "5530ac74051ea2b81a83c0e386f83114398c5cd157fb47ad13e4bea33a3d4027",
        )
