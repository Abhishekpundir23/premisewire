"""Replay synthetic menu scores without loading model packages or model outputs."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from experiments.routing import score, study
from premisewire import canonical


class RoutingScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = study.questions()
        cls.tasks = study.schedule()
        cls.design = study.fingerprint()
        # Keep archive rejection tests cheap. Profiles and menus stay as generated.
        for name, value in [
            ("questions", cls.cases),
            ("schedule", cls.tasks),
            ("fingerprint", cls.design),
        ]:
            cls.enterClassContext(patch.object(score, name, return_value=value))

    def archive(self, pick):
        rows = []
        for task in self.tasks:
            key = pick(task)
            logits = [-10 + int(x == key) for x in task.options]
            top = -1 if task.order == 0 else logits.index(max(logits))
            rows.append([task.key, logits, 12, 100 + task.order, top])
        return dict(
            study=self.design,
            packages=study.PACKAGES,
            model=study.MODELS["1.7B"],
            predictions=rows,
        )

    def test_exact_semantics_across_rotations_and_unmasked_token_diagnostics(self):
        archive = self.archive(lambda t: t.question.gold)
        report = score.score(archive, details=True)
        self.assertEqual(report["model"], "1.7B")
        self.assertEqual(set(report["details"]), {q.key for q in self.cases})
        for split, panel in report["splits"].items():
            n = sum(q.split == split for q in self.cases)
            self.assertEqual(panel["cases"], n)
            for arm, m in panel["methods"].items():
                self.assertEqual(m["exact"], n)
                self.assertEqual(m["action"], n)
                for metric in ("invalid", "unsafe_retain", "unstable", "extra_fields"):
                    self.assertEqual(m[metric], 0)
                if arm == "deterministic":
                    self.assertEqual(m["rotations"], 0)
                    self.assertIsNone(m["first_exact"])
                    self.assertIsNone(m["median_us"])
                    self.assertIsNone(m["total_us"])
                else:
                    self.assertEqual(m["first_exact"], n)
                    self.assertEqual(m["outside_menu"], n)
                    self.assertEqual(m["rotations"], 7 * n)
                    self.assertEqual(m["tokens"], 7 * n * 12)
                    self.assertEqual(m["total_us"], n * 721)
                    self.assertEqual(m["median_us"], 721)
            for pair in panel["paired"].values():
                self.assertEqual(pair, dict(both=n, left_only=0, right_only=0, neither=0))

    def test_advancement_uses_run_deltas_and_all_thresholds_on_primary_only(self):
        archive = self.archive(lambda t: "retain" if t.arm == "jobs" else t.question.gold)
        report = score.score(archive)
        panel = report["splits"]["heldout"]
        runs = panel["fields_vs_jobs"]
        held = [q for q in self.cases if q.split == "heldout"]
        deltas = Counter()
        for q in held:
            deltas[q.group] += q.gold != "retain"
        self.assertEqual(runs["delta_by_group"], deltas)
        self.assertEqual(runs["helped"], sum(v > 0 for v in deltas.values()))
        self.assertEqual(runs["tied"], sum(v == 0 for v in deltas.values()))
        self.assertEqual(runs["hurt"], 0)
        self.assertTrue(report["primary"]["advance"])
        self.assertIsNone(score.score(archive | dict(model=study.MODELS["0.6B"]))["primary"])

        # One extra token disqualifies the otherwise perfect Fields path.
        i = next(
            i
            for i, t in enumerate(self.tasks)
            if t.arm == "fields" and t.question.split == "heldout"
        )
        archive["predictions"][i][2] += 1
        failed = score.score(archive)["primary"]
        self.assertFalse(failed["advance"])
        self.assertEqual([k for k, v in failed["criteria"].items() if not v], ["tokens"])

        tied = score.score(self.archive(lambda t: t.question.gold))["primary"]
        self.assertFalse(tied["advance"])
        self.assertFalse(tied["criteria"]["more_exact"])
        self.assertFalse(tied["criteria"]["more_runs_helped"])

    def test_joint_errors_and_scope_accounting(self):
        methods = {"jobs": "retain", "fields": "both", "guidance": "review"}
        archive = self.archive(lambda task: methods[task.arm])
        report = score.score(archive)
        self.assertNotIn("details", report)
        panel = report["splits"]["heldout"]
        cases = [q for q in self.cases if q.split == "heldout"]
        counts = Counter(q.gold for q in cases)
        n = len(cases)
        jobs, fields, guidance = (panel["methods"][arm] for arm in study.ARMS)
        self.assertEqual(jobs["unsafe_retain"], n - counts["retain"])
        self.assertEqual(fields["unnecessary_asks"], counts["retain"])
        self.assertEqual(fields["exact"], counts["both"])
        self.assertEqual(guidance["exact"], counts["review"])
        self.assertEqual(fields["action"], guidance["action"])
        self.assertEqual(fields["action"], n - counts["retain"] - counts["deny"] - counts["wait"])
        allowed = [
            0
            if q.select != q.confirmed or q.grant not in ("both", q.select)
            else 2
            if q.select == "both"
            else 1
            for q in cases
        ]
        self.assertEqual(fields["extra_fields"], 2 * n - sum(allowed))
        self.assertEqual(fields["extra_cases"], n - allowed.count(2))
        self.assertEqual(guidance["extra_fields"], 0)
        for pair, row in panel["paired"].items():
            left, right = pair.split("_vs_")
            self.assertEqual(row["left_only"], counts[methods[left]])
            self.assertEqual(row["right_only"], counts[methods[right]])
            self.assertEqual(row["both"], 0)
            self.assertEqual(sum(row.values()), n)
        for gold, group in panel["by_gold"].items():
            self.assertEqual(group["cases"], counts[gold])
            self.assertEqual(group["exact"]["fields"], counts[gold] if gold == "both" else 0)
        self.assertEqual(
            sum(g["exact"]["jobs"] for g in panel["by_group"].values()), counts["retain"]
        )

    def test_sum_logits_by_meaning_and_reject_tied_semantic_choices(self):
        # Jobs has six small wins for retain and one stronger win for wait.
        # Fields always ranks A first. Each label occupies A exactly once.
        archive = self.archive(lambda t: "retain")
        for task, row in zip(self.tasks, archive["predictions"], strict=True):
            if task.arm == "jobs" and task.order == 6:
                row[1] = [-10 + 7 * int(x == "wait") for x in task.options]
            elif task.arm == "fields":
                row[1] = [1, 0, 0, 0, 0, 0, 0]
            elif task.arm == "guidance":
                row[1] = [0] * 7
            row[4] = row[1].index(max(row[1]))
        report = score.score(archive, details=True)
        for row in report["details"].values():
            jobs = row["choices"]["jobs"]
            self.assertEqual(jobs["rotations"], ["retain"] * 6 + ["wait"])
            self.assertEqual(jobs["label"], "wait")
            self.assertEqual(row["choices"]["fields"]["label"], "invalid")
            self.assertEqual(row["choices"]["guidance"]["rotations"], ["invalid"] * 7)
        for split in report["splits"].values():
            self.assertEqual(split["methods"]["jobs"]["unstable"], split["cases"])
            self.assertEqual(
                split["methods"]["jobs"]["first_exact"], split["by_gold"]["retain"]["cases"]
            )
            self.assertEqual(split["methods"]["fields"]["invalid"], split["cases"])
            self.assertEqual(split["methods"]["guidance"]["action"], 0)

    def test_wrong_bindings_and_malformed_measurements_fail_closed(self):
        archive = self.archive(lambda t: "retain")
        rows = archive["predictions"]
        first = rows[0]
        for patch_data in [
            {"study": "unrecognized"},
            {"model": "1.7B"},
            {"packages": {}},
            {"extra": 0},
            {"predictions": rows[1:]},
            {"predictions": rows[::-1]},
        ]:
            with self.assertRaises(ValueError):
                score.score(archive | patch_data)
        for i, bad in [
            (0, rows[1][0]),
            (1, [1] * 6),
            (1, [1] * 6 + [True]),
            (1, [1] * 6 + [2**53]),
            (2, 0),
            (2, len(self.tasks[0].text.encode()) + 1),
            (2, True),
            (3, 0),
            (3, 60_000_001),
            (3, True),
            (4, -2),
            (4, 7),
            (4, False),
            (4, first[1].index(min(first[1]))),
        ]:
            row = first.copy()
            row[i] = bad
            with self.subTest(i=i, bad=bad), self.assertRaises(ValueError):
                score.score(archive | dict(predictions=[row, *rows[1:]]))
        with patch.object(score, "BUDGET", 83), self.assertRaisesRegex(ValueError, "budget"):
            score.score(archive)

    def test_file_reader_rejects_duplicate_keys_and_oversize_archives(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scores.json"
            archive = self.archive(lambda t: "review")
            path.write_text(canonical(archive))
            self.assertEqual(score.load(path), archive)
            for raw in [b'{"study":1,"study":2}', b"{}" + b" " * score.LIMIT]:
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    score.load(path)
