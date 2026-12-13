"""Exercise the offline renderer without reading or generating model predictions."""

import json
import unittest

from experiments.temporal import explorer


def _fixture():
    # A placeholder with no model identity and no substantive answers.
    case = {
        "key": "fixture",
        "workflow": "test",
        "scenario": "Display a literal </script> tag.",
        "node": "example",
        "historical": "rely",
        "current": "wait",
        "availability": "missing_inputs",
        "missing": ["example"],
        "then_status": "supported",
        "now_status": None,
        "same_evidence": None,
        "records": {"json": "{}", "prose": "A < B", "explicit": "{}"},
    }
    choices = {
        task: {arm: ["abstain"] * 5 for arm in ("json", "prose", "explicit")}
        for task in ("historical", "current")
    }
    return {"cases": [case], "models": {"test": {"fixture": choices}}}


class TemporalExplorerTest(unittest.TestCase):
    def test_standalone_page_round_trips_all_input_and_order_data(self):
        data = _fixture()
        page = explorer.render(data)
        raw = page.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[
            0
        ]
        self.assertEqual(json.loads(raw), data)
        self.assertNotIn("<", raw)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__STUDY_DATA__"):
            self.assertNotIn(value, page)

    def test_pairing_requires_the_same_unique_cases(self):
        data = _fixture()
        data["cases"].append(data["cases"][0])
        with self.assertRaisesRegex(ValueError, "unique"):
            explorer.render(data)
        data = _fixture()
        data["models"]["unpaired"] = {}
        with self.assertRaisesRegex(ValueError, "same cases"):
            explorer.render(data)

    def test_incomplete_or_unknown_answers_cannot_change_score_totals(self):
        for value in (None, ["abstain"] * 4, ["abstain"] * 6, ["unknown"] * 5):
            with self.subTest(value=value):
                data = _fixture()
                data["models"]["test"]["fixture"]["historical"]["prose"] = value
                with self.assertRaisesRegex(ValueError, "five paired choices"):
                    explorer.render(data)
        data = _fixture()
        data["cases"][0]["current"] = "abstain"
        with self.assertRaisesRegex(ValueError, "expected decision"):
            explorer.render(data)
