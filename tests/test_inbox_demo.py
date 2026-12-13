"""Check the local inbox replay against event order and independent full checks."""

import json
import unittest
from collections import Counter
from itertools import permutations
from unittest.mock import patch

from examples import inbox_demo


class InboxDemoTest(unittest.TestCase):
    def test_all_orders_preserve_one_record_or_stay_pending(self):
        data = inbox_demo.records()
        self.assertEqual(set(data["orders"]), {"".join(p) for p in permutations("abur")})
        outcomes = Counter()
        for order, steps in data["orders"].items():
            with self.subTest(order=order):
                completion = None
                for i, (event, step) in enumerate(zip(order, steps, strict=True)):
                    fresh = i < order.index("u")
                    check = data["checks"][step["checkpoint"]["snapshot"]]
                    self.assertEqual(check["current"], fresh)
                    self.assertEqual(step["checkpoint"]["revision"], 1 if fresh else 2)
                    self.assertEqual(check["origins"], [] if fresh else ["build"])
                    self.assertEqual(check["issued_action"], "refresh")
                    self.assertTrue(check["same_action"])
                    if event in "ab":
                        result = step["result"]
                        outcome = "duplicate" if completion else "recorded" if fresh else "stale"
                        self.assertEqual(result["outcome"], outcome)
                        outcomes[outcome] += 1
                        self.assertEqual(result["delivery"], check)
                        if outcome == "recorded":
                            completion = {"revision": 1, "delivery": check}
                        self.assertEqual(result["completion"], completion)
                    else:
                        self.assertIsNone(step["result"])
                    self.assertEqual(step["request"]["completion"], completion)
                    self.assertEqual(
                        step["request"]["state"], "completed" if completion else "pending"
                    )
        self.assertEqual(outcomes, {"duplicate": 16, "recorded": 16, "stale": 16})

    def test_page_embeds_only_local_records(self):
        page = inbox_demo.render()
        payload = page.split('<script type="application/json" id="records">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(payload), inbox_demo.records())
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__RECORDS__", "Lab approved the device", ".sqlite"):
            self.assertNotIn(value, page)
        with patch.object(inbox_demo, "records", return_value=["</script><b>data</b>"]):
            self.assertEqual(inbox_demo.render().count("</script>"), 2)
