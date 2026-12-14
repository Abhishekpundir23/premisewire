"""Test the frozen experiment without using checkpoint outputs or model libraries."""

import unittest
from collections import Counter
from copy import deepcopy

from experiments.scope.score import _decode, score
from experiments.scope.study import (
    ARMS,
    LABELS,
    MODELS,
    ORDERS,
    PACKAGES,
    fingerprint,
    questions,
    schedule,
)


def fixture(choose):
    predictions = []
    for t in schedule():
        pick = choose(t)
        logits = [int(label == pick) for label in t.options]
        predictions.append([t.key, logits, 100])
    return dict(
        study=fingerprint(), model=MODELS["1.7B"], packages=PACKAGES, predictions=predictions
    )


class ScopeDesign(unittest.TestCase):
    def test_balanced_label_blind_pairs(self):
        tasks = schedule()
        self.assertEqual(len(tasks), 512)
        self.assertEqual(len({t.key for t in tasks}), 512)
        self.assertEqual(Counter(q.split for q in questions()), {"development": 24, "heldout": 40})
        for q in questions():
            group = [t for t in tasks if t.question == q]
            self.assertEqual(len(group), 8)
            for arm in ARMS:
                self.assertCountEqual(
                    [t.options.index(q.gold) for t in group if t.arm == arm], ORDERS
                )
            for n in ORDERS:
                prose, typed = sorted((t for t in group if t.order == n), key=lambda t: t.arm)
                self.assertEqual(prose.options, typed.options)
                self.assertIn(q.text, prose.text)
                plain = typed.text
                for label in LABELS:
                    plain = plain.replace('{"select":"' + label + '"} ', "")
                self.assertEqual(prose.text, plain)
                self.assertNotIn(q.key, typed.text)
        self.assertEqual(len({q.group for q in questions()}), 16)

    def test_perfect_selections_simulate_policy_without_extra_fields(self):
        d = score(fixture(lambda t: t.question.gold))["panels"]["heldout"]
        self.assertEqual(d["paired"]["decisions"]["both"], 160)
        p = d["methods"]["typed"]
        self.assertEqual(p["counts"]["always_right"], 40)
        self.assertEqual(p["counts"]["clarify"], 40)
        self.assertEqual(p["counts"]["prompt_tokens"], 16000)
        g = p["all_grants"]
        self.assertEqual(g["episodes"], 160 * 4 * 18)
        self.assertEqual(g["exact_outcomes"], g["episodes"])
        self.assertEqual(g["expected_denials"], 40 * 18 * 7)
        self.assertEqual(g["stale_passes"], 40 * 3 * 5)
        for k in (
            "missing_returned_fields",
            "extra_returned_fields",
            "fields_outside_grant",
            "unsafe_fallback",
            "unexpected_answers_on_denial",
            "explicit_stale_reliance",
        ):
            self.assertEqual(g[k], 0)
        self.assertEqual(
            g["with_model_bytes"] - g["application_bytes"],
            72 * (p["counts"]["prompt_bytes"] + 2 * 160),
        )
        rule = d["methods"]["rule"]["all_grants"]
        self.assertEqual(rule["with_model_bytes"], rule["application_bytes"])

    def test_status_shortcut_measurement_and_conservative_policy(self):
        d = score(fixture(lambda t: "status" if t.arm == "prose" else t.question.gold))
        panel = d["panels"]["heldout"]
        self.assertEqual(
            panel["paired"]["decisions"], dict(both=40, typed_only=120, prose_only=0, neither=0)
        )
        self.assertEqual(set(panel["paired"]["typed_minus_prose_by_group"].values()), {12})
        p = panel["methods"]["prose"]
        self.assertEqual(p["counts"]["over"], 80)
        self.assertEqual(p["counts"]["under"], 80)
        self.assertEqual(p["all_grants"]["fields_outside_grant"], 0)
        self.assertEqual(p["all_grants"]["unexpected_answers_on_denial"], 40 * 2 * 18)
        self.assertEqual(p["full_grant"]["unsafe_fallback"], 80 * 5)
        self.assertEqual(p["full_grant"]["explicit_stale_reliance"], 0)
        for row in d["rows"]:
            self.assertEqual(row["safe"], row["rule"] if row["rule"] == row["gold"] else "clarify")
        self.assertEqual(panel["methods"]["safe"]["counts"]["inferences"], 160)

    def test_ties_and_position_bias(self):
        d = score(fixture(lambda t: None if t.arm == "typed" else t.options[0]))
        methods = d["panels"]["heldout"]["methods"]
        self.assertEqual(methods["typed"]["letters"], {"-": 160})
        self.assertEqual(methods["prose"]["letters"], {"A": 160})
        self.assertEqual(methods["prose"]["counts"]["unstable"], 40)
        self.assertEqual(methods["safe"]["counts"]["clarify"], 40)
        self.assertEqual(methods["safe"]["all_grants"]["answered"], 0)

    def test_rejects_incomplete_reordered_unbound_and_invalid_trials(self):
        tasks = schedule()
        raw = fixture(lambda t: t.question.gold)
        for key, value in (
            ("model", {}),
            ("study", "0" * 64),
            ("packages", {}),
            ("extra", 0),
            ("predictions", raw["predictions"][:-1]),
            ("predictions", list(reversed(raw["predictions"]))),
        ):
            with self.assertRaises(ValueError):
                _decode(raw | {key: value}, tasks)
        for index, value in (
            (0, None),
            (1, [0] * 3),
            (1, [0] * 3 + [True]),
            (1, [2**53] * 4),
            (2, False),
            (2, 10000),
        ):
            bad = deepcopy(raw)
            bad["predictions"][0][index] = value
            with self.assertRaises(ValueError):
                _decode(bad, tasks)
