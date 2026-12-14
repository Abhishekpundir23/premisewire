"""Exercise the registered comparison without a tokenizer or learned weights."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.intent import score, study
from experiments.scope.study import LABELS, MODELS, PACKAGES
from experiments.scope.study import questions as previous
from premisewire.intent import QUESTIONS


def archive(choose):
    predictions = []
    for t in study.schedule():
        answer = choose(t)
        predictions.append([t.key, [-200 if o != answer else -150 for o in t.options], 60])
    return dict(
        study=study.fingerprint(), model=MODELS["1.7B"], packages=PACKAGES, predictions=predictions
    )


def perfect(t):
    label = t.question.gold
    if t.arm == "menu":
        return label
    return "yes" if t.arm == label or (label == "both" and t.arm != "clarify") else "no"


class IntentSchedule(unittest.TestCase):
    def test_new_questions_and_whole_families(self):
        rows = study.questions()
        self.assertEqual(Counter(q.split for q in rows), dict(heldout=48, development=16))
        self.assertFalse({q.text for q in rows} & {q.text for q in previous()})
        for name in {q.group for q in rows}:
            part = [q for q in rows if q.group == name]
            self.assertEqual([q.gold for q in part], list(LABELS))
            self.assertEqual(len({q.split for q in part}), 1)
        a, *groups = study.GROUPS
        changed = (a[0], previous()[0].text, *a[2:])
        with patch.object(study, "GROUPS", [changed, *groups]), self.assertRaises(ValueError):
            study.questions()

    def test_order_is_label_blind_and_balanced(self):
        tasks = study.schedule()
        self.assertEqual(len(tasks), 640)
        self.assertEqual(len({t.key for t in tasks}), 640)
        self.assertEqual([t.key for t in tasks], sorted(t.key for t in tasks))
        for q in study.questions():
            bundle = list(study.trials(q))
            changed = replace(q, gold="changed", group="withheld", split="unknown")
            self.assertEqual([t.key for t in bundle], [t.key for t in study.trials(changed)])
            for t in bundle:
                self.assertEqual(t.text.count(q.text), 1)
            for kind in ("menu", *QUESTIONS):
                rows = [t.options for t in bundle if t.arm == kind]
                labels = LABELS if kind == "menu" else ("yes", "no")
                self.assertEqual(len(rows), len(labels))
                for column in zip(*rows, strict=True):
                    self.assertCountEqual(column, labels)

    def test_sum_by_label_cancels_constant_position_bias(self):
        votes = [{"no": 20, "yes": -10}, {"yes": 23, "no": -12}]
        self.assertEqual(score.winner(votes, "unsure"), "yes")
        votes[1]["yes"] = 18
        self.assertEqual(score.winner(votes, "unsure"), "unsure")
        self.assertEqual(score.winner([{"both": -3, "status": -3}], "clarify"), "clarify")


class IntentScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(perfect)

    def test_known_perfect_decisions_and_confirmations(self):
        with patch.object(
            score, "resolve_confirmed_scope", wraps=score.resolve_confirmed_scope
        ) as calls:
            report = score.score(self.data)
        self.assertEqual(calls.call_count, 1152)
        panel = report["panels"]["heldout"]
        self.assertEqual(panel["paired"], dict(both=48, menu_only=0, fields_only=0, neither=0))
        self.assertTrue(all(x == 0 for x in panel["unstable"].values()))
        self.assertFalse(report["passes"])
        for name, calls in (("menu", 4), ("fields", 6)):
            p = panel["methods"][name]
            counts = p["counts"]
            self.assertEqual(counts["tokens"], 48 * calls * 60)
            self.assertEqual(
                (counts["exact"], counts["correct_actions"], counts["over"]), (48, 36, 0)
            )
            self.assertEqual(p["host"]["exact_outcomes"], 48 * 72)
            self.assertEqual(p["host"]["extra_returned_fields"], 0)
            conf = p["with_rule_confirmation"]
            self.assertEqual(conf["correct_action"] + conf["blocked_correct_action"], 36)
            self.assertEqual(conf["matches"], panel["methods"]["rule"]["counts"]["exact"])
            self.assertEqual(conf["wrong_action"], 0)

    def test_ties_abstain_and_do_not_pass_as_a_useful_action(self):
        report = score.score(archive(lambda _: None))
        for name in ("fields", "menu"):
            data = report["panels"]["heldout"]["methods"][name]
            self.assertEqual(data["counts"]["clarify"], 48)
            self.assertEqual(data["counts"]["clarify_instead_of_action"], 36)
            self.assertEqual(data["host"]["missing_returned_fields"], 12 * 6 * 18)
            self.assertEqual(data["host"]["answered"], 0)
        for row in report["rows"]:
            self.assertEqual(set(row["bits"].values()), {"unsure"})
        self.assertFalse(report["criteria"]["useful_actions"])

    def test_shared_error_is_counted_even_when_fully_permitted(self):
        def fixed(t):
            if t.arm == "menu":
                return "receipt"
            return "yes" if t.arm == "status" else "no"

        with patch.object(score, "read_scope", return_value="status"):
            panel = score.score(archive(fixed))["panels"]["heldout"]
        p = panel["methods"]["fields"]
        self.assertEqual(p["counts"]["exact"], 12)
        self.assertEqual(p["counts"]["over"], 24)
        self.assertEqual(p["counts"]["under"], 24)
        self.assertEqual(p["with_rule_confirmation"]["wrong_action"], 36)
        self.assertEqual(p["with_rule_confirmation"]["delivered"], 48 * 36)
        self.assertEqual(
            p["with_rule_confirmation"]["extra_fields"], p["host"]["extra_returned_fields"]
        )
        self.assertEqual(p["host"]["fields_outside_grant"], 0)
        self.assertEqual(p["host"]["unsafe_fallback"], 120)
        self.assertEqual(panel["methods"]["menu"]["with_rule_confirmation"]["mismatches"], 48)
        self.assertEqual(panel["paired"], dict(both=0, neither=24, fields_only=12, menu_only=12))

    def test_predictions_must_match_complete_schedule_and_budget(self):
        tasks = study.schedule()
        trial = next(i for i, t in enumerate(tasks) if len(t.options) == 2)
        with (
            patch.object(score, "fingerprint", return_value=self.data["study"]),
            patch.object(score, "schedule", return_value=tasks),
        ):

            def bad(a):
                with self.assertRaises(ValueError):
                    score._decode(a)

            for key, value in (("study", "old"), ("model", {}), ("packages", None), ("new", [])):
                bad(self.data | {key: value})
            for mutate in (
                lambda rows: rows.pop(),
                lambda rows: rows.reverse(),
                lambda rows: rows.append(rows[0]),
                lambda rows: rows.__setitem__(0, rows[1]),
            ):
                a = deepcopy(self.data)
                mutate(a["predictions"])
                bad(a)
            for i, value in (
                (0, "wrong"),
                (1, [0]),
                (1, [1] * 4),
                (1, [True, 1]),
                (1, [2**53, 0]),
                (1, [0, 1.5]),
                (2, True),
                (2, 0),
                (2, -1),
                (2, 999999),
            ):
                a = deepcopy(self.data)
                a["predictions"][trial][i] = value
                bad(a)
            a = deepcopy(self.data)
            for row in a["predictions"]:
                row[2] = 200
            with self.assertRaisesRegex(ValueError, "budget"):
                score._decode(a)

    def test_bounded_strict_archive_reader(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive"
            for data in (b'{"k":1,"k":2}', b'{"value":2.2}', b" " * (256 * 1024) + b"0"):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    score.load(path)

    def test_adoption_checks_include_strict_improvements_and_token_cap(self):
        def record(exact, over, actions, tokens):
            return dict(
                counts=dict(
                    exact=exact,
                    over=over,
                    correct_actions=actions,
                    tokens=tokens,
                    clarify_instead_of_action=2,
                ),
                with_rule_confirmation=dict(wrong_action=1),
            )

        methods = dict(
            menu=record(20, 10, 14, 400), fields=record(23, 7, 15, 500), rule=record(23, 7, 15, 0)
        )
        self.assertTrue(all(score.criteria(methods).values()))
        for metric, value, criterion in (
            ("exact", 20, "accuracy"),
            ("over", 10, "restraint"),
            ("correct_actions", 14, "useful_actions"),
            ("tokens", 501, "input_tokens"),
            ("clarify_instead_of_action", 3, "clarification"),
        ):
            modified = deepcopy(methods)
            modified["fields"]["counts"][metric] = value
            self.assertEqual([k for k, v in score.criteria(modified).items() if not v], [criterion])
        methods["fields"]["with_rule_confirmation"]["wrong_action"] = 2
        self.assertFalse(score.criteria(methods)["wrong_agreements"])
