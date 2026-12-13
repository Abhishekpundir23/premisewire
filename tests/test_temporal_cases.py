"""Freeze the question balance and exercise the independent evidence reader."""

import unittest
from collections import Counter, defaultdict

from experiments.receiver.reader import replay as compare
from experiments.temporal.cases import cases
from experiments.temporal.reader import replay


class TemporalCasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = cases()
        cls.groups = defaultdict(list)
        for row in cls.rows:
            cls.groups[row["workflow"]].append(row)

    def test_schema_and_distinct_opaque_histories(self):
        self.assertEqual(len(self.rows), 48)
        self.assertEqual(self.rows, cases())
        self.assertEqual(set(self.groups), {"audio", "mosaic", "wordgrid"})
        self.assertEqual(len({r["key"] for r in self.rows}), 48)
        histories = set()
        for row in self.rows:
            self.assertEqual(
                set(row),
                set(
                    "key workflow scenario node before reviewed accepted latest unavailable restored historical current".split()
                ),
            )
            self.assertRegex(row["key"], "^[a-z]{10}$")
            self.assertNotIn(row["key"], row["scenario"])
            self.assertIsInstance(row["unavailable"], tuple)
            self.assertIsInstance(row["restored"], bool)
            histories.add((row["reviewed"], row["accepted"], row["latest"], row["unavailable"]))
        self.assertEqual(len(histories), 48)

    def test_balanced_current_answers_with_matched_reviews_in_each_workflow(self):
        for rows in self.groups.values():
            self.assertEqual(len(rows), 16)
            self.assertEqual(len({r["scenario"] for r in rows}), 1)
            self.assertEqual(Counter(r["historical"] for r in rows), {"rely": 10, "reject": 6})
            self.assertEqual(
                Counter(r["current"] for r in rows),
                {"rely": 4, "refresh": 4, "reject": 4, "wait": 4},
            )
            shared = defaultdict(set)
            for row in rows:
                shared[row["accepted"]].add(row["current"])
            # Most cases have a different future for the exact same archive.
            matched = sum(len(shared[row["accepted"]]) > 1 for row in rows)
            self.assertGreaterEqual(matched, 15)
            for answer in ("refresh", "reject", "wait"):
                self.assertEqual(
                    Counter(r["historical"] for r in rows if r["current"] == answer),
                    {"rely": 2, "reject": 2},
                )
            for field in ("then_status", "now_status"):
                self.assertEqual(
                    {replay(r)[field] for r in rows} - {None},
                    {"supported", "refuted", "conflict", "unknown"},
                )

    def test_writer_prefixes_and_accepted_evidence(self):
        for row in self.rows:
            prior = {}
            for stage in ("before", "reviewed", "accepted", "latest"):
                if row[stage] is None:
                    continue
                streams = defaultdict(list)
                for line in row[stage].splitlines():
                    if not line or ":" not in line.split()[0]:
                        continue
                    writer, number = line.split()[0].split(":")
                    streams[writer].append(line)
                    self.assertEqual(int(number), len(streams[writer]))
                for owner, prefix in prior.items():
                    self.assertEqual(streams[owner][: len(prefix)], prefix)
                prior = streams
            target = row["node"]
            baseline = compare(row["before"], row["reviewed"], target, [])
            accepted = compare(row["reviewed"], row["accepted"], target, [])
            self.assertEqual(baseline["before"], "supported")
            self.assertTrue(accepted["current"], row["key"])
            self.assertEqual(accepted["after"], replay(row)["then_status"])

    def test_replay_reads_records_without_looking_at_the_expected_answers(self):
        for row in self.rows:
            visible = {k: row[k] for k in ("node", "accepted", "latest", "unavailable")}
            answer = replay(visible)
            self.assertEqual(
                set(answer), {"then_status", "now_status", "same_evidence", "historical", "current"}
            )
            for k in ("historical", "current"):
                self.assertEqual(answer[k], row[k], row["key"])
            # Simulate a reachable authority reporting the accepted source itself.
            identical = replay(visible | {"latest": row["accepted"], "unavailable": ()})
            self.assertTrue(identical["same_evidence"])
            self.assertEqual(identical["current"], row["historical"])

    def test_same_evidence_does_not_imply_support_and_equal_status_can_require_refresh(self):
        for rows in self.groups.values():
            answers = [replay(r) for r in rows]
            unchanged = [a for a in answers if a["same_evidence"]]
            self.assertEqual(Counter(a["current"] for a in unchanged), {"rely": 4, "reject": 1})
            positive = [a for a in answers if a["then_status"] == a["now_status"] == "supported"]
            self.assertEqual(Counter(a["current"] for a in positive), {"rely": 4, "refresh": 2})
            self.assertTrue(
                all(a["same_evidence"] is False for a in answers if a["current"] == "refresh")
            )

    def test_missing_authority_missing_node_and_restored_outage(self):
        for rows in self.groups.values():
            absent = [r for r in rows if r["latest"] is None]
            missing = [r for r in rows if r["unavailable"]]
            self.assertEqual(len(absent), 2)
            self.assertEqual(len(missing), 2)
            self.assertTrue(all(not r["unavailable"] for r in absent))
            for group in (absent, missing):
                self.assertEqual({r["historical"] for r in group}, {"rely", "reject"})
                for row in group:
                    answer = replay(row)
                    self.assertIsNone(answer["now_status"])
                    self.assertIsNone(answer["same_evidence"])
                    self.assertEqual(answer["current"], "wait")
            (restored,) = (r for r in rows if r["restored"])
            self.assertEqual(restored["latest"], restored["accepted"])
            self.assertEqual(restored["current"], "rely")
            during = restored | {"unavailable": (restored["node"],)}
            self.assertEqual(replay(during)["current"], "wait")
