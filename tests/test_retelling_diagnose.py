"""An exploratory field count never changes the primary verdict."""

import unittest

from experiments.retelling.diagnose import _inspect
from experiments.retelling.score import flags
from premisewire import canonical


class Diagnostics(unittest.TestCase):
    def test_strict_fences_and_unknown_values_stay_invalid(self):
        claim = dict(event="withheld", revision=None, now="unverified")
        rows = []
        for raw in [
            "```json\n" + canonical(claim) + "\n```",
            canonical(claim | dict(now="refuted", revision=2)),
            "comment " + canonical(claim),
            canonical([claim]),
            canonical(claim | dict(revision=True, now=["pass"])),
        ]:
            self.assertEqual(flags(raw, claim), ["invalid"])
            rows.append(dict(claim=claim, answers=dict(mcp=dict(raw=raw, flags=["invalid"]))))
        before = canonical(rows)
        result = _inspect(rows, "mcp")
        self.assertEqual(result["literal_now"], dict(unverified=1, refuted=1, other=1))
        self.assertEqual(
            result["counts"],
            dict(
                cases=5,
                invalid=5,
                unreadable=2,
                fenced=1,
                held=3,
                held_non_null_revision=2,
                event_equal=3,
                revision_equal=1,
                pair_equal=1,
            ),
        )
        self.assertEqual(before, canonical(rows))
