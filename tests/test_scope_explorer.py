"""Check the offline explorer with placeholder answers and the real menu schedule."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from experiments.scope import explorer
from experiments.scope.study import LABELS, MODELS, ORDERS, questions, schedule


def _reports():
    menus = {(t.question.key, t.order): list(t.options) for t in schedule() if t.arm == "typed"}
    reports = {}
    for n, size in enumerate(MODELS):
        rows = []
        for i, q in enumerate(questions()):
            rule = q.gold if i % 3 else "clarify"
            prose = [q.gold if (i + k) % 2 else "receipt" for k in ORDERS]
            typed = [q.gold if (i + n) % 3 else LABELS[k] for k in ORDERS]
            rows.append(
                dict(
                    vars(q),
                    menus=[menus[q.key, k] for k in ORDERS],
                    rule=rule,
                    prose=prose,
                    typed=typed,
                    safe=rule if all(t == rule for t in typed) else "clarify",
                )
            )
        reports[size] = {"model": MODELS[size], "rows": rows}
    return reports


class ScopeExplorerTest(unittest.TestCase):
    def test_projects_both_models_and_all_rotations_in_question_order(self):
        reports = _reports()
        reports["1.7B"]["rows"].reverse()
        reports["1.7B"]["rows"][0]["irrelevant"] = "unpublished value"
        with patch.dict(explorer.GLOSS, status="Literal </script> & __STYLE_HASH__"):
            html = explorer.render(reports)
        data = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[
            0
        ]
        self.assertNotIn("<", data)
        payload = json.loads(data)
        self.assertEqual(payload["gloss"]["status"], "Literal </script> & __STYLE_HASH__")
        self.assertEqual(payload["models"], {m: r["rows"] for m, r in _reports().items()})
        self.assertEqual(html.count("</script>"), 2)
        self.assertIn("default-src 'none'", html)
        for marker in (" src=", "https:", "__SCOPE_DATA__", ".innerHTML", "unpublished value"):
            self.assertNotIn(marker, html)
        for tag in ("style", "script"):
            body = html.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", html)

    def test_missing_swapped_or_repeated_inputs_are_rejected(self):
        reports = _reports()
        with self.assertRaisesRegex(ValueError, "both model sizes"):
            explorer.render({"1.7B": reports["1.7B"]})
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            explorer.render(dict.fromkeys(reports, reports["1.7B"]))
        rows = reports["1.7B"]["rows"]
        rows[-1] = rows[0]
        with self.assertRaisesRegex(ValueError, "exactly one row"):
            explorer.render(reports)

    def test_checks_annotations_baseline_predictions_and_menu_order(self):
        for field, value in (
            ("split", "heldout"),
            ("gold", "both"),
            ("rule", "receipt"),
            ("safe", "receipt"),
            ("menus", [list(LABELS)] * 4),
            ("typed", None),
            ("typed", ["status"] * 3),
            ("prose", ["missing"] * 4),
            ("prose", ["both"] * 5),
        ):
            with self.subTest(field=field, value=value):
                reports = _reports()
                reports["1.7B"]["rows"][0][field] = value
                with self.assertRaises(ValueError):
                    explorer.render(reports)
