"""Check display stability, paired removals and the distinction between forced and actual paths."""

import shutil
import struct
import unittest

from experiments.report_append.design import (
    LETTERS,
    MODELS,
    MORE,
    Job,
    fingerprint,
    metadata,
    schedule,
    stamp,
)
from experiments.report_append.replay import replay
from experiments.report_append.score import compare, rule, score, script

FROZEN = "766b39b13c19c71720a32cfbab66b7ec777f8f1fa0d8f0bdecc44f0119fc647d"


class ReportAppendStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.peer = replay(peer=bool(shutil.which("node")))

    def test_withdraw_exactly_the_target_including_those_missing_from_first_view(self):
        self.assertEqual(fingerprint(), FROZEN)
        originals = {c.question: c for c in self.cases if c.kind != "withdrawn"}
        removed = {c.question: c for c in self.cases if c.kind == "withdrawn"}
        self.assertEqual((len(self.cases), len(originals), len(removed)), (256, 144, 112))
        self.assertEqual(set(removed), {q for q, c in originals.items() if c.target})
        self.assertEqual(sum(c.kind == "outside" for c in originals.values()), 16)
        for q, c in removed.items():
            base = originals[q]
            self.assertEqual(base.target in base.extra, base.kind == "outside")
            self.assertIsNone(c.target)
            self.assertEqual(c.full.labels, tuple(s for s in base.full.labels if s != base.target))
            self.assertNotIn(base.target, c.order)
            self.assertCountEqual(c.full.labels, c.order)

    @unittest.skipUnless(shutil.which("node"), "Node.js peer required")
    def test_same_checked_choices_and_stale_declines_in_both_readers(self):
        self.assertEqual(
            self.peer,
            dict(views=256, expanded=105, answers=112, declines=144, stale=24, blocked=24),
        )
        self.assertEqual(sum(c.full.labels != c.order for c in self.cases), 105)
        self.assertEqual(
            sum(x != c.full.labels[i] for c in self.cases for i, x in enumerate(c.first.labels)),
            229,
        )

    def test_relabelling_preserves_display_order_and_position_on_expansion(self):
        jobs = schedule(self.cases)
        self.assertEqual(len(jobs), 900)
        self.assertEqual(len(set(jobs)), 900)
        self.assertEqual(schedule(self.cases), jobs)
        unique = set(jobs)
        for job in jobs:
            other = Job(job.question, job.screen, not job.reverse, job.extra)
            self.assertIn(other, unique)
            self.assertEqual(job.options(), other.options())
            self.assertEqual(
                job.letters().translate(str.maketrans(LETTERS, LETTERS[::-1])), other.letters()
            )
            self.assertEqual(len(job.options()), len(set(job.letters())))
            if job.extra:
                old = Job(job.question, job.screen, job.reverse)
                self.assertIn(old, unique)
                self.assertTrue(job.letters().startswith(old.letters()[:-2]))
                self.assertEqual(job.letters()[-1], old.letters()[-1])
            for model in MODELS:
                prompt = job.render(model)
                shown = [s.split(" = ") for s in prompt.splitlines() if " = " in s]
                self.assertEqual("".join(key for key, _ in shown), job.letters())
                rows = job.screen.rows + job.extra
                self.assertEqual([name for _, name in shown[: len(rows)]], list(rows))
                self.assertEqual(" = Show all reports" in prompt, job.partial)
                self.assertEqual("\nOther reports\n" in prompt, bool(job.extra))

    def test_count_new_heading_and_names_only_when_opened(self):
        for inspect, turns, words, lines in (
            (False, 16, [5192, 4957, 4751], [1936, 1979, 1915]),
            (True, 78, [5192, 6180, 5231], [1936, 2436, 2143]),
        ):
            results = script(self.cases, inspect)
            for path, w, n in zip(("full", "replace", "append"), words, lines, strict=True):
                row = results[path]
                self.assertEqual(row["expanded"], 0 if path == "full" else turns)
                self.assertEqual((row["words"], row["lines"], row["outside"]), (w, n, 16))

    def test_forcing_open_does_not_count_as_an_actual_choice(self):
        c = next(c for c in self.cases if c.kind == "outside")
        choices = {}
        for reverse in (False, True):
            choices[Job(c.question, c.full, reverse)] = c.target
            choices[Job(c.question, c.first, reverse)] = MORE if reverse else None
            choices[Job(c.question, c.first, reverse, c.extra)] = c.first.labels[0]
        result = compare([c], choices)
        first, second = result["primary"], result["relabelled"]
        self.assertEqual(first["forced"], second["forced"])
        self.assertEqual(first["forced"]["append_errors"], 1)
        self.assertEqual(first["append"]["unnecessary"], 1)
        self.assertEqual(first["new_errors"], 0)
        self.assertEqual(second["new_errors"], 1)
        self.assertEqual(second["append"]["changed"], 1)
        self.assertEqual(second["replace"]["outside"], 1)

    def test_neither_text_rule_recovers_the_distractor_cases(self):
        for method, expansions in (("exact", 49), ("overlap", 46)):
            result = rule(self.cases, method)
            for row in result.values():
                self.assertEqual(row["append"]["expanded"], expansions)
                self.assertEqual(row["append"]["outside"], 0)
                self.assertEqual(row["different"], 0)
                self.assertEqual(row["forced"]["different"], 0)

    def test_ties_decline_and_incomplete_or_changed_measurements_fail(self):
        cases = [next(c for c in self.cases if c.kind == "outside")]
        rows = []
        for job in schedule(cases):
            zeros = struct.pack(">f", 0.0) * len(job.options())
            rows.append([stamp(job.render("q17")), 80, 100, zeros.hex()])
        data = dict(meta=metadata("q17", FROZEN), rows=rows, mlx_bytes=100, rss_bytes=100)
        result = score("q17", data, FROZEN, cases)
        self.assertEqual(result["ties"], len(rows))
        self.assertEqual(result["primary"]["append"]["unnecessary"], 1)
        for changes in (
            dict(rows=rows[:-1]),
            dict(rows=rows[::-1]),
            dict(rss_bytes=True),
            dict(meta=metadata("q06", FROZEN)),
            dict(other=1),
        ):
            with self.assertRaises(ValueError):
                score("q17", {**data, **changes}, FROZEN, cases)
