"""Check stimulus isolation, matching and the pre-inference tokenizer gate."""

import unittest
from collections import Counter, defaultdict
from dataclasses import replace
from types import SimpleNamespace

from experiments.routing import study
from experiments.routing.predict import _encode


class RoutingStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = study.schedule()

    def test_rotation_matching_across_presentations(self):
        by_case = defaultdict(dict)
        keys = [task.key for task in self.tasks]
        self.assertEqual(len(keys), 1344)
        self.assertEqual(keys, sorted(set(keys)))
        for task in self.tasks:
            self.assertIn(task.question.text, task.text)
            self.assertIn(study.evidence(task.question, task.arm), task.text)
            by_case[task.question.key][task.arm, task.order] = task
        self.assertEqual(len(by_case), 64)
        for group in by_case.values():
            for position in range(7):
                self.assertCountEqual(
                    [group["jobs", i].options[position] for i in range(7)], study.LABELS
                )
            for rotation in range(7):
                same = [group[arm, rotation] for arm in study.ARMS]
                self.assertEqual(len({task.options for task in same}), 1)
                self.assertEqual(
                    len({t.text.replace(study.evidence(t.question, t.arm), "") for t in same}), 1
                )

    def test_prompt_contains_no_scoring_target_or_split_marker(self):
        for t in self.tasks:
            q = replace(t.question, gold="hidden", split="secret", group="unseen")
            self.assertEqual(t.text, study._prompt(q, t.arm, t.options))
            self.assertNotIn("fingerprint", t.text)
            self.assertNotIn("https:", t.text)

    def test_gates_limit_evidence_and_field_projection(self):
        seen = Counter()
        for q in study.questions():
            jobs = study.evidence(q, "jobs")
            fields = study.evidence(q, "fields")
            if q.confirmed != q.select or q.grant not in (q.select, "both"):
                seen["withheld"] += 1
                self.assertEqual(jobs, "Evidence withheld.")
                self.assertEqual(fields, jobs)
                continue
            seen[q.select] += 1
            self.assertEqual(len(jobs.splitlines()), 1 + len(q.samples))
            self.assertNotIn("receipt_current", jobs)
            self.assertNotIn("status=", jobs)
            self.assertNotIn("Docs", jobs)
            self.assertEqual(len(fields.splitlines()), 2 + len(q.samples) - q.opening)
            self.assertEqual("status=" in fields, q.select != "receipt")
            self.assertEqual("receipt_current=" in fields, q.select != "status")
            self.assertNotIn("Build#", fields)
            if q.opening > 1:
                self.assertNotIn("R1 ", fields)
        self.assertEqual(set(seen), {"withheld", "status", "receipt", "both"})

    def test_no_history_access_when_unconfirmed(self):
        q = replace(self.tasks[0].question, samples=None, observations=None, confirmed=None)
        for arm in ("jobs", "fields"):
            self.assertEqual(study.evidence(q, arm), "Evidence withheld.")
        with self.assertRaises(ValueError):
            study.evidence(q, "other")

    def test_fingerprint_and_tokenizer_preflight(self):
        self.assertEqual(study.fingerprint(), study.fingerprint())
        t = self.tasks[0]

        def fake(ids):
            def encode(text, *, add_special_tokens):
                self.assertFalse(add_special_tokens)
                if text == t.text:
                    return ids
                return [ord(text[-1])]

            return SimpleNamespace(encode=encode)

        letters, prompts = _encode(fake([5, 6]), [t])
        self.assertEqual(letters, list(range(65, 72)))
        self.assertEqual(prompts, [[5, 6]])
        for tokenizer in [
            fake([]),
            fake([0] * (study.BUDGET // 2 + 1)),
            SimpleNamespace(encode=lambda *a, **kw: [1]),
            SimpleNamespace(encode=lambda *a, **kw: [1, 2]),
        ]:
            with self.assertRaises(ValueError):
                _encode(tokenizer, [t, t])
