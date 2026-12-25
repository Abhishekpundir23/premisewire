"""Check the scenario labels independently of the action and refusal selectors."""

import unittest
from collections import Counter
from itertools import product

from experiments.build_actions.cases import cases as previous
from experiments.build_explanation.cases import stamp
from experiments.build_explanation.reference import first_seen
from experiments.build_refusals.cases import FROZEN, cases
from experiments.build_reopen.__main__ import check, expected, inputs

ACTIONS = ("keep", "replace", "first", "plan", "hold")


def shape(case):
    """Ignore run identifiers and conclusions when comparing the two poll histories."""
    return tuple(
        (case["modes"][f"{side}_mode"], tuple(sorted(first_seen(series).items())))
        for side, series in zip(("left", "right"), case["series"], strict=True)
    )


def live_action(case, trial):
    # Compare archive identities directly. A new first record retires the old plan.
    if trial["status"] in ("withdrawn", "recaptured", "changed", "unavailable"):
        return "hold"
    rows = trial["rows"]
    if rows["first"] == case["old"]["rows"]["first"]:
        return "keep" if rows["second"] == case["old"]["rows"]["second"] else "replace"
    if None in rows["first"]["first"]:
        return "hold"
    # The independent reference enumerated complete histories consistent with this answer.
    counts = trial["first"]["updated"]
    if not counts["shared"] or counts["left"] == counts["right"] == counts["shared"] == 1:
        return "first"
    return "plan"


class RefusalCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = list(cases())

    def test_new_shapes_and_balanced_scenarios(self):
        self.assertEqual(stamp(self.items), FROZEN)
        self.assertEqual(len({item["name"] for item in self.items}), 60)
        shapes = {shape(item["case"]) for item in self.items}
        self.assertEqual(len(shapes), 60)
        self.assertTrue(shapes.isdisjoint(shape(item["case"]) for item in previous()))
        widths, outcomes = Counter(), Counter()
        for item in self.items:
            case = item["case"]
            key = item["gold"], item["stale"]
            widths[*key, len(case["host"]["required"])] += 1
            job = case["host"]["required"][0]
            outcomes[*key, case["series"][0][-1]["jobs"][job]["conclusion"]] += 1
        for counts, strata in (
            (widths, (4, 5, 6)),
            (outcomes, ("success", "failure", "timed_out")),
        ):
            self.assertEqual(counts, {k: 2 for k in product(ACTIONS, (False, True), strata)})

    def test_labels_describe_verified_snapshots(self):
        for item in self.items:
            case, shown, live = item["case"], item["shown"], item["live"]
            with self.subTest(run=item["name"]):
                self.assertEqual(live_action(case, live), item["gold"])
                bookmark = case["bookmark"]
                original = expected(bookmark, shown)
                current = expected(bookmark, live)
                self.assertEqual(original != current, item["stale"])
                options = dict(expected=case["host"], bookmark=bookmark)
                check(inputs(case), options, live)
                if item["stale"]:
                    self.assertEqual(shown["name"], "same")
                    check(inputs(case), options, shown)
                    if item["gold"] == "keep":
                        self.assertEqual(live["name"], "reapproved")
                        self.assertNotEqual(original["samples"], current["samples"])
                        self.assertEqual(dict(original, samples=current["samples"]), current)

    def test_holds_cover_unavailable_and_revoked_permissions(self):
        holds = [(s["stale"], s["live"]) for s in self.items if s["gold"] == "hold"]
        fresh = [t for stale, t in holds if not stale]
        self.assertEqual(
            {t["status"] for t in fresh},
            {"withdrawn", "recaptured", "changed", "unavailable", "replan"},
        )
        self.assertTrue(any(t["name"] == "first-gap" for t in fresh))
        self.assertEqual(
            {t["name"] for stale, t in holds if stale},
            {
                "withdraw-first",
                "withdraw-second",
                "withdraw-1",
                "withdraw-2",
                "withdraw-3",
                "withdraw-on-failure",
            },
        )
