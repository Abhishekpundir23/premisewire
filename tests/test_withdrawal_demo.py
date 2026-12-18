"""The offline page must retain each policy's trial and the order of its desks."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import withdrawal_demo as demo
from experiments.withdrawals import _CASES, _METHODS, _PEERS


def embedded(page):
    raw = page.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(raw)


class WithdrawalDemo(unittest.TestCase):
    def setUp(self):
        # The study tests run the producer processes. Distinct labels here catch
        # accidental substitution of one policy's results for another's.
        self.data = dict(
            cases=len(_CASES),
            peers=list(_PEERS),
            methods={key: dict(messages=i) for i, key in enumerate(_METHODS)},
            details={
                case.name: {key: dict(affected=case.affected, method=key) for key in _METHODS}
                for case in _CASES
            },
        )

    def test_every_schedule_and_recipient_is_preserved_without_a_new_trial(self):
        with patch.object(demo, "benchmark", side_effect=AssertionError("unexpected replay")):
            data = embedded(demo.render(self.data))
        for key in ("methods", "peers", "details"):
            self.assertEqual(data[key], self.data[key])
        scenarios = data["scenarios"]
        self.assertCountEqual([key for key, *_ in scenarios], self.data["details"])
        self.assertEqual(len({label for _, label, _, _ in scenarios}), self.data["cases"])
        self.assertTrue(all(event and story for _, _, event, story in scenarios))

    def test_refuse_a_missing_scenario_or_a_different_desk_order(self):
        with self.assertRaises(ValueError):
            demo.render(dict(self.data, peers=list(reversed(_PEERS))))
        self.data["details"].pop("partition")
        with self.assertRaises(ValueError):
            demo.render(self.data)

    def test_study_remains_inert_in_a_standalone_page(self):
        marker = "</script><script>__STYLE_HASH__"
        self.data["methods"]["probe"]["label"] = marker
        page = demo.render(self.data)
        self.assertNotIn(marker, page)
        self.assertEqual(embedded(page)["methods"], self.data["methods"])
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(block.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
