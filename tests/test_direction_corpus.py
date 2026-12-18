"""Check that field order is the only difference within each pair of model inputs."""

import unittest
from collections import Counter, defaultdict
from itertools import permutations
from unittest.mock import patch

from experiments.direction import corpus
from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture


class DirectionCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = corpus.cases()

    def test_distinct_cases_and_no_pair_crosses_the_split(self):
        self.assertEqual(self.records, corpus.cases())
        self.assertEqual(len({c.key for c in self.records}), 64)
        pairs = defaultdict(list)
        for c in self.records:
            pairs[c.pair].append(c)
        self.assertEqual(len(pairs), 32)
        directions = Counter()
        for pair, (a, b) in pairs.items():
            self.assertEqual((a.split, a.field), (b.split, b.field))
            self.assertEqual(a.row["id"], pair)
            self.assertNotEqual(a.before, a.after)
            self.assertEqual((a.before, a.after), (b.after, b.before))
            # Exact JSON comparison distinguishes Boolean values from the integers 0 and 1.
            swapped = dict(a.row["cause"], fields={a.field: [a.after, a.before]})
            self.assertEqual(canonical(dict(a.row, cause=swapped)), canonical(b.row))
            directions[a.split, a.field] += 1
        self.assertEqual(
            directions,
            {
                ("development", "status"): 6,
                ("heldout", "status"): 18,
                ("development", "receipt_current"): 2,
                ("heldout", "receipt_current"): 6,
            },
        )

    def test_every_revision_has_every_direction_once(self):
        blocks = defaultdict(Counter)
        for c in self.records:
            revision = c.row["cause"]["revision"]
            self.assertEqual(c.split, "development" if revision < 5 else "heldout")
            self.assertEqual(
                c.row,
                dict(
                    id=c.pair,
                    attention="new",
                    cause=dict(
                        kind="change", revision=revision, fields={c.field: [c.before, c.after]}
                    ),
                ),
            )
            self.assertIs(c.counterfactual, c.field == "receipt_current" and c.before is False)
            blocks[revision][c.field, c.before, c.after] += 1
        self.assertEqual(set(blocks), set(range(3, 11)))
        expected = Counter(
            ("status", a, b) for a, b in permutations(["supported", "refuted", "unknown"], 2)
        )
        expected.update([("receipt_current", True, False), ("receipt_current", False, True)])
        for counts in blocks.values():
            self.assertEqual(counts, expected)

    def test_only_mirrors_skip_packet_verification(self):
        with patch.object(
            corpus, "verify_review_cause", wraps=corpus.verify_review_cause
        ) as verify:
            actual = corpus.cases()
        keys = [call.kwargs["case_id"] for call in verify.call_args_list]
        self.assertCountEqual(keys, [c.key for c in actual if not c.counterfactual])

    def test_receipt_mirror_cannot_be_published_by_reversing_job_progress(self):
        # A later attempt cannot renew an earlier receipt, even with identical job outcomes.
        samples = corpus._history(7620001, 3, "success", "success")
        with self.assertRaisesRegex(WireError, "attempt order"):
            build_feed(case_id="reverse", samples=[*samples[:-1], samples[-3]])

        # Marking an already completed job as pending again within the same attempt is invalid.
        def capture(state):
            return _capture(7620002, "d" * 40, 90360, 1, state, "in_progress", "success")

        start = capture("in_progress")
        with self.assertRaisesRegex(WireError, "completed job"):
            build_feed(case_id="reverse", samples=[start, capture("success"), start])

    def test_abort_on_disagreement_with_job_reference(self):
        with (
            patch.object(corpus, "_observation", return_value=dict(status="unknown")),
            self.assertRaisesRegex(ValueError, "job-derived transition"),
        ):
            corpus.cases()
