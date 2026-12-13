"""The offline worksheet exposes only selected observations and blank reviewer fields."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256

from premisewire import WireError
from premisewire.pilot import freeze_pilot, pilot_sheet
from premisewire.pilot_demo import demo_plan
from premisewire.pilot_sheet import render_sheet

_NAME = "</script><img src=x> & 測試 __SHEET_DATA__ __SCRIPT_HASH__"


def _sheet():
    return {
        "format": "premisewire/pilot-sheet/1",
        "pilot": "1a" * 32,
        "repository": "demo/paintbox",
        "workflow_id": 82,
        "required": [_NAME, "__proto__"],
        "scope": "development",
        "cases": [
            {
                "id": "test-1",
                "run_id": 71,
                "sha": "a" * 40,
                "before": {
                    "attempt": 1,
                    "jobs": {
                        _NAME: dict(id=31, status="completed", conclusion="success"),
                        "__proto__": dict(id=32, status="completed", conclusion="failure"),
                    },
                },
                "after": {
                    "attempt": 2,
                    "jobs": {
                        _NAME: dict(id=None, status="missing", conclusion=None),
                        "__proto__": dict(id=33, status="queued", conclusion=None),
                    },
                },
            }
        ],
    }


def _data(page):
    return json.loads(
        page.split('<script type="application/json" id="sheet">')[1].split("</script>")[0]
    )


class PilotSheetTest(unittest.TestCase):
    def test_development_sheet_cannot_expose_exclusions_or_holdout_cases(self):
        frozen = freeze_pilot(demo_plan())
        sheet = pilot_sheet(frozen, expected=frozen["digest"])
        page = render_sheet(sheet)
        self.assertEqual(_data(page), sheet)
        shown = {item["id"] for item in sheet["cases"]}
        hidden = set(frozen["assignments"]) - shown
        self.assertTrue(shown and hidden)
        for key in hidden:
            self.assertNotIn(key, page)

    def test_names_are_inert_and_review_material_is_not_embedded(self):
        sheet = _sheet()
        enriched = deepcopy(sheet)
        enriched["exclusions"] = [{"id": "private"}]
        enriched["holdout"] = [{"id": "unseen"}]
        row = enriched["cases"][0]
        row["receipt_current"] = False
        row["after"]["run_conclusion"] = "failure"
        row["before"]["jobs"]["Optional"] = dict(id=12, status="completed", conclusion="failure")
        row["after"]["jobs"][_NAME]["state"] = "unknown"
        original = deepcopy(enriched)
        page = render_sheet(enriched)
        self.assertEqual(enriched, original)
        self.assertEqual(page, render_sheet(sheet))
        self.assertEqual(_data(page), sheet)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)

    def test_offline_policy_allows_only_the_fixed_script_and_styles(self):
        page = render_sheet(_sheet())
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        for rule in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(rule, page)
        for unwanted in (
            "unsafe-inline",
            "localStorage",
            "sessionStorage",
            "fetch(",
            "XMLHttpRequest",
        ):
            self.assertNotIn(unwanted, page)

    def test_empty_scope_and_invalid_input(self):
        sheet = _sheet() | {"scope": "holdout", "cases": []}
        page = render_sheet(sheet)
        self.assertEqual(_data(page), sheet)
        self.assertIn("No cases in this selection", page)
        self.assertNotIn("test-1", page)
        with self.assertRaises(WireError):
            render_sheet(sheet | {"format": "premisewire/pilot-plan/1"})
        with self.assertRaises(WireError):
            render_sheet(sheet | {"cases": [{}]})
