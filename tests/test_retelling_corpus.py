"""Audit what each retelling receives independently of the model scorer."""

import unittest
from collections import Counter
from itertools import pairwise
from unittest.mock import patch

from experiments.retelling.corpus import _RUNS, cases
from premisewire import canonical


class RetellingCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = cases()

    def test_repeatable_split_by_distinct_history(self):
        self.assertEqual(self.items, cases())
        self.assertEqual(len({row[0] for row in _RUNS}), 16)
        self.assertEqual(len({c.key for c in self.items}), 64)
        self.assertEqual(
            Counter(c.run for c in self.items), {f"run-{i:02d}": 4 for i in range(1, 17)}
        )
        for c in self.items:
            self.assertEqual(c.split, "development" if c.run <= "run-04" else "heldout")
            self.assertEqual(c.key, c.timeline["id"])
            self.assertEqual(c.key, c.tool["id"])
            self.assertEqual(set(c.tool), {"id", "attention", "cause"})
            self.assertEqual(canonical(c.tool), canonical(c.expected))

    def test_each_run_has_one_held_row_without_values_or_position(self):
        counts = Counter()
        for c in self.items:
            cause = c.expected["cause"] or {}
            if cause.get("kind") in ("access", "withheld"):
                counts[c.run] += 1
                self.assertEqual(
                    c.timeline,
                    dict(id=c.key, allowed=False, previously_allowed=cause["kind"] == "access"),
                )
                self.assertEqual(
                    c.tool, dict(id=c.key, attention="new", cause={"kind": cause["kind"]})
                )
        self.assertEqual(counts, {c.run: 1 for c in self.items})

    def test_first_edge_can_be_recovered_from_only_the_selected_window(self):
        for c in self.items:
            if "observations" not in c.timeline:
                continue
            self.assertEqual(set(c.timeline), {"id", "observations", "prior_issue"})
            rows = c.timeline["observations"]
            field = {"status": "status", "receipt": "receipt_current"}[c.select]
            self.assertTrue(all(set(r) == {"revision", field} for r in rows))
            self.assertEqual([r["revision"] for r in rows], list(range(rows[0]["revision"], 9)))
            for a, b in pairwise(rows):
                if a[field] == b[field]:
                    continue
                if b[field] is None:
                    event = dict(kind="lost")
                elif a[field] is None:
                    event = dict(kind="restored")
                else:
                    event = dict(kind="change", fields={field: [a[field], b[field]]})
                self.assertEqual(c.tool["cause"], dict(event, revision=b["revision"]))
                self.assertEqual(c.tool["attention"], "new")
                break
            else:
                self.assertIsNone(c.tool["cause"])
                self.assertEqual(
                    c.tool["attention"], "open" if c.timeline["prior_issue"] else "clear"
                )

    def test_heldout_coverage_and_recovered_failure(self):
        events = Counter()
        recovered = 0
        for c in self.items:
            if c.split != "heldout":
                continue
            event = c.expected["cause"]
            if event and event["kind"] == "change":
                if c.select == "receipt":
                    self.assertEqual(event["fields"], {"receipt_current": [True, False]})
                    events["expiry"] += 1
                else:
                    _, after = event["fields"]["status"]
                    events[after] += 1
                    if (
                        after == "refuted"
                        and c.timeline["observations"][-1]["status"] == "supported"
                    ):
                        recovered += 1
            else:
                events[event["kind"] if event else c.expected["attention"]] += 1
        self.assertGreater(recovered, 0)
        self.assertEqual(
            events,
            dict(
                refuted=6,
                supported=6,
                expiry=6,
                open=6,
                clear=6,
                withheld=6,
                access=6,
                lost=3,
                restored=3,
            ),
        )

    def test_disagreement_with_independent_job_calculation_aborts(self):
        with patch("experiments.retelling.corpus._reference", return_value=("open", None)):
            with self.assertRaisesRegex(ValueError, "MCP and job reference disagree"):
                cases()
