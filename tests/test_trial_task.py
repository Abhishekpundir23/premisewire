"""Offline reviewer pages include only the assigned observations and suggestions."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

from premisewire import WireError, canonical
from premisewire.pilot import freeze_pilot
from premisewire.pilot_demo import demo_plan
from premisewire.trial import design_trial, response_template, trial_task
from premisewire.trial_task import render_task


def _data(page, block="task"):
    return json.loads(
        page.split(f'<script type="application/json" id="{block}">')[1].split("</script>")[0]
    )


def _digest(task):
    data = {k: v for k, v in task.items() if k != "digest"}
    return task | {"digest": sha256(canonical(data).encode()).hexdigest()}


class TrialTaskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frozen = freeze_pilot(demo_plan())
        design = design_trial(
            frozen, expected=frozen["digest"], reviewers=["reader-one", "reader-two"]
        )
        cls.task = trial_task(frozen, design, expected=design["digest"], reviewer="reader-one")
        cls.hidden = set(frozen["assignments"]) - {c["id"] for c in cls.task["cases"]}

    def test_only_issued_observations_and_labels(self):
        source = deepcopy(self.task)
        source["peer"] = "private"
        manual = next(c for c in source["cases"] if c["method"] == "manual")
        manual["receipt_current"] = True
        manual["before"]["jobs"]["Build"]["state"] = "supported"
        manual["after"]["jobs"]["Optional"] = {"id": 123}
        manual["after"]["run_conclusion"] = "failure"
        other = next(c for c in source["cases"] if c["method"] == "assisted")
        other["suggestion"]["peer"] = "private"
        original = deepcopy(source)
        page = render_task(source)
        self.assertEqual(source, original)
        self.assertEqual(page, render_task(self.task))
        self.assertEqual(_data(page), self.task)
        self.assertNotIn("reader-two", page)
        self.assertTrue(self.hidden)
        for key in self.hidden:
            self.assertNotIn(key, page)

    def test_job_names_do_not_change_script_or_style(self):
        name = "</script><img src=x> & 測試 $task $prior __SCRIPT_HASH__"
        task = deepcopy(self.task)
        task["required"] = [name, "__proto__"]
        for row in task["cases"]:
            for key in ("before", "after"):
                jobs = row[key]["jobs"]
                row[key]["jobs"] = {name: jobs["Build"], "__proto__": jobs["Tests"]}
            if row["suggestion"]:
                row["suggestion"]["revisit"] = [name]
        task = _digest(task)
        blank = response_template(task)
        page = render_task(task, resume=blank)
        self.assertEqual(_data(page), task)
        self.assertEqual(_data(page, "prior"), blank["responses"])
        self.assertEqual(page.count("</script>"), 3)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        for rule in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(rule, page)
        for unsafe in (
            "unsafe-inline",
            "<img",
            "innerHTML",
            "fetch(",
            "localStorage",
            "sessionStorage",
        ):
            self.assertNotIn(unsafe, page)

    def test_no_suggestion_on_manual_cases_even_with_matching_digest(self):
        task = deepcopy(self.task)
        manual = next(c for c in task["cases"] if c["method"] == "manual")
        manual["suggestion"] = next(c["suggestion"] for c in task["cases"] if c["suggestion"])
        with self.assertRaises(WireError):
            render_task(_digest(task))

    def test_resume_preserves_skips_corrections_and_untouched_cases(self):
        prior = response_template(self.task)
        skip = dict(status=None, receipt_current=None, elapsed_ms=11)
        prior["responses"][0]["history"] = [
            skip,
            dict(status="refuted", receipt_current=False, elapsed_ms=42),
            dict(status="unknown", receipt_current=True, elapsed_ms=None),
        ]
        prior["responses"][1]["history"] = [skip]
        original = deepcopy(prior)
        page = render_task(self.task, resume=prior)
        self.assertEqual(prior, original)
        self.assertEqual(_data(page), self.task)
        self.assertEqual(_data(page, "prior"), original["responses"])
        self.assertIsNone(_data(render_task(self.task), "prior"))

    def test_resume_rejects_wrong_task_extra_labels_and_noncontiguous_history(self):
        blank = response_template(self.task)
        gap = deepcopy(blank)
        gap["responses"][1]["history"] = [dict(status=None, receipt_current=None, elapsed_ms=1)]
        for prior in (
            blank | {"task": "0" * 64},
            blank | {"reviewer": "reader-two"},
            blank | {"reference": {}},
            gap,
        ):
            with self.subTest(keys=prior.keys()), self.assertRaises(WireError):
                render_task(self.task, resume=prior)

    def test_empty_task_and_inconsistent_inputs(self):
        task = _digest(self.task | {"cases": []})
        data = _data(render_task(task))
        self.assertEqual(response_template(data)["responses"], [])
        for invalid in ({}, self.task | {"reviewer": "different"}, task | {"cases": [{}]}):
            with self.subTest(keys=invalid.keys()), self.assertRaises(WireError):
                render_task(invalid)
