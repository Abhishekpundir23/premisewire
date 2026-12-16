"""Test the locked comparison and host replay without loading a model."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from experiments.clarify import score, study
from experiments.scope.study import LABELS, MODELS, PACKAGES


def make_archive(pick):
    predictions = []
    for t in study.schedule():
        chosen = pick(t)
        scores = [-100 + 20 * int(label == chosen) for label in t.options]
        predictions.append([t.key, scores, 100])
    return dict(
        study=study.fingerprint(), model=MODELS["1.7B"], packages=PACKAGES, predictions=predictions
    )


class ClarificationDesign(unittest.TestCase):
    def test_families_and_balanced_meanings(self):
        rows = study.questions()
        self.assertEqual(len(rows), 64)
        held = [q for q in rows if q.split == "heldout"]
        self.assertEqual(Counter(q.gold for q in held), dict.fromkeys(LABELS, 12))
        self.assertEqual(len({q.group for q in held}), 12)
        self.assertEqual(len({q.opening for q in rows} | {q.reply for q in rows}), 80)
        for stop in study.STOPS:
            group = [q for q in held if q.kind == stop]
            self.assertEqual(len(group), 3)
            self.assertEqual({q.anchor for q in group}, {"status", "receipt"})

    def test_paired_placements_are_blind_to_labels(self):
        tasks = study.schedule()
        keys = [t.key for t in tasks]
        self.assertEqual(len(set(keys)), 512)
        self.assertEqual(keys, sorted(keys))
        for q in study.questions():
            group = list(study.trials(q))
            hidden = replace(q, gold="hidden", kind="hidden", group="hidden", split="other")
            self.assertEqual([t.key for t in group], [t.key for t in study.trials(hidden)])
            for d, f in zip(group[::2], group[1::2], strict=True):
                self.assertEqual((d.order, d.options), (f.order, f.options))
                self.assertEqual((d.arm, f.arm), ("direct", "focused"))
                for t in (d, f):
                    self.assertIn(q.opening, t.text)
                    self.assertIn(q.reply, t.text)
                    self.assertIn(study.followup(t.arm, q.anchor), t.text)
            for column in zip(*(t.options for t in group[::2]), strict=True):
                self.assertCountEqual(column, LABELS)

    def test_host_replays_all_grants_and_interruption_points(self):
        outcomes = score.check_host()
        self.assertEqual(sum(outcomes.values()), 2048)
        self.assertEqual(outcomes["answered"], 20)
        self.assertEqual(outcomes["denied"], 112)
        self.assertEqual(outcomes["superseded"], 40)
        self.assertEqual(outcomes["unavailable"], 20)
        for state in ("unsupported", "cancelled", "skipped", "replaced"):
            self.assertEqual(outcomes[state], 256)

    def test_controls_and_corrections(self):
        trial = make_archive(lambda t: t.question.gold if t.arm == "focused" else t.question.anchor)
        with patch.object(score, "read_scope", return_value="status"):
            report = score.score(trial)
        h = report["panels"]["heldout"]
        self.assertEqual(h["paired"], dict(both=12, neither=0, direct_only=0, focused_only=36))
        self.assertEqual(set(h["delta"].values()), {3})
        self.assertEqual(h["unchanged_exact"], 12)
        self.assertTrue(report["passes"])
        f = h["methods"]["focused"]
        self.assertEqual(f["counts"]["correct_actions"], 36)
        self.assertEqual(f["agreement"]["wrong"], 0)
        self.assertEqual(f["agreement"]["reads"], 24)
        self.assertEqual(f["counts"]["tokens"], 19200)
        self.assertEqual(f["counts"]["calls"], 192)
        self.assertEqual(f["counts"]["turns"], 48)
        self.assertEqual(h["methods"]["direct"]["counts"]["retained_after_switch"], 12)
        self.assertEqual(h["methods"]["direct"]["by_kind"]["switch"]["exact"], 0)
        self.assertEqual(h["methods"]["direct"]["agreement"]["stopped_action"], 6)

    def test_matching_incorrect_readers_and_terminal_states(self):
        with patch.object(score, "read_scope", return_value="both"):
            panel = score.score(make_archive(lambda t: "both"))["panels"]["heldout"]
        for method in panel["methods"].values():
            self.assertEqual(method["counts"]["over"], 36)
            self.assertEqual(method["counts"]["stop_errors"], 12)
            self.assertEqual(method["agreement"]["wrong"], 30)
            self.assertEqual(method["agreement"]["wrong_reads"], 30)
            self.assertEqual(method["agreement"]["extra_fields"], 36)
            self.assertEqual(
                method["outcomes"], dict(cancelled=12, unsupported=12, answered=42, denied=126)
            )

    def test_ties_abstain_and_rotations_count_once(self):
        trial = make_archive(lambda _: None)
        for row in trial["predictions"]:
            row[1][0] += 1
        data = score.score(trial)
        for row in data["rows"]:
            self.assertEqual((row["direct"], row["focused"]), ("clarify", "clarify"))
        h = data["panels"]["heldout"]
        self.assertEqual(h["methods"]["direct"]["counts"]["unstable"], 48)
        self.assertEqual(h["methods"]["focused"]["counts"]["exact"], 12)
        self.assertFalse(data["passes"])

    def test_integrity_and_budget(self):
        a = make_archive(lambda t: t.question.gold)
        with (
            patch.object(score, "fingerprint", return_value=a["study"]),
            patch.object(score, "schedule", return_value=study.schedule()),
        ):
            for name, value in (
                ("study", "bad"),
                ("extra", {}),
                ("packages", None),
                ("model", "1.7B"),
                ("predictions", a["predictions"][:-1]),
                ("predictions", a["predictions"][::-1]),
            ):
                with self.assertRaises(ValueError):
                    score.decode_trial(a | {name: value})
            for col, val in (
                (0, "bad"),
                (1, [0] * 3),
                (1, [False] * 4),
                (1, [2**53] * 4),
                (1, [0.0] * 4),
                (2, 0),
                (2, True),
                (2, 1000000),
            ):
                b = deepcopy(a)
                b["predictions"][0][col] = val
                with self.assertRaises(ValueError):
                    score.decode_trial(b)
            for row in a["predictions"]:
                row[2] = 300
            with self.assertRaisesRegex(ValueError, "budget"):
                score.decode_trial(a)
