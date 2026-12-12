import http.client
import json
import threading
import unittest
from http.server import HTTPServer

from premisewire import digest, parse
from premisewire.studio import Handler


class ReviewStudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)

    def request(self, path, data=None, *, code=200, **headers):
        client = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        self.addCleanup(client.close)
        client.request(
            "GET" if data is None else "POST",
            path,
            None if data is None else json.dumps(data),
            {"Content-Type": "application/json"} | headers,
        )
        response = client.getresponse()
        body = response.read()
        self.assertEqual(response.status, code, body[:200])
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
        if response.getheader("Content-Type").startswith("application/json"):
            return json.loads(body)
        return body

    def test_bundled_workflow_is_stateless(self):
        self.assertIn(b'href="/review"', self.request("/"))
        for path in ("/review", "/review.js", "/review.css"):
            self.assertTrue(self.request(path))
        sample = self.request("/api/review-example")
        original = self.request("/api/review", sample)
        result = original["result"]
        self.assertEqual(original["goal"], "visit.ready")
        self.assertEqual(original["reports"], json.loads(sample["proposal"])["reports"])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["proposed"], "supported")
        self.assertIn("report:scheduler:2", result["targets"]["scheduler:3"])

        choices = {"scheduler:1": {"reading": "unclear", "ref": None}}
        decisions = {"review_id": result["review_id"], "choices": choices}
        edited = sample | {"decisions": decisions}

        def preview():
            return self.request("/api/review", edited)["result"]

        self.assertEqual(preview()["preview"], "supported")
        choices["scheduler:3"] = {"reading": "withdraw", "ref": None}
        incomplete = preview()
        self.assertEqual(incomplete["issues"][0]["id"], "scheduler:3")
        self.assertEqual(incomplete["possible"], [])
        self.assertIsNone(incomplete["preview"])
        choices["scheduler:3"]["ref"] = "report:scheduler:2"
        combined = preview()
        self.assertEqual(combined["preview"], "unknown")
        self.assertEqual(
            combined["change"], {"reports": ["scheduler:1", "scheduler:3"], "minimum": True}
        )
        self.assertEqual(combined["requires_assertion"], ["scheduler:2"])
        choices["scheduler:1"]["reading"] = "unresolved"
        pending = preview()
        self.assertIsNone(pending["preview"])
        self.assertEqual(pending["unresolved"], ["scheduler:1"])
        self.assertEqual(self.request("/api/review", sample), original)
        self.assertEqual(self.request("/api/review-example"), sample)
        self.assertNotIn("envelope", pending)
        self.assertNotIn("receipt", pending)

    def test_pasted_reports_require_strict_json_and_matching_snapshot(self):
        data = self.request("/api/review-example")
        result = self.request("/api/review", data)["result"]
        draft = json.loads(data["proposal"])
        draft["reports"][0]["text"] = "New report"
        altered = {
            **data,
            "proposal": json.dumps(draft),
            "decisions": {"review_id": result["review_id"], "choices": {}},
        }
        self.request("/api/review", altered, code=400)
        duplicate = data["proposal"].replace("{", '{"goal":"visit.ready",', 1)
        for changes in (
            {"proposal": duplicate},
            {"proposal": draft},
            {"proposal": "null"},
            {"source": "wire 1 other\nsource scheduler tech.assigned"},
            {"decisions": []},
            {"path": "/tmp/local.pw"},
        ):
            with self.subTest(fields=changes.keys()):
                self.request("/api/review", data | changes, code=400)
        self.request("/api/review", data, Origin="https://example.org", code=403)
        self.request("/api/review", data, **{"Content-Type": "text/plain"}, code=415)
        self.request("/api/review-example", Origin="https://example.org", code=403)

    def test_saved_choices_are_bound_and_strictly_decoded(self):
        base = self.request("/api/review-example")
        key = self.request("/api/review", base)["result"]["review_id"]
        decisions = {
            "review_id": key,
            "choices": {"scheduler:3": {"reading": "withdraw", "ref": "report:scheduler:2"}},
        }
        raw = json.dumps(decisions)
        restored = self.request("/api/review", base | {"decisions": raw})
        self.assertEqual(restored["choices"], decisions["choices"])
        self.assertEqual(restored, self.request("/api/review", base | {"decisions": decisions}))
        for bad in (
            "null",
            raw.replace(key, "stale"),
            raw.replace('"choices":', '"choices":{}, "choices":'),
        ):
            self.request("/api/review", base | {"decisions": bad}, code=400)

    def test_qualified_references_keep_their_own_evidence(self):
        source = 'wire 1 visit\nsource depot stock\ndepot:1 + stock "Inventory count"'
        proposal = {
            "format": "premisewire/review/1",
            "goal": "stock",
            "digest": digest(*parse(source)),
            "reports": [
                dict(id="depot:1", atom="stock", text="Out of stock", reading="no", ref=None),
                dict(
                    id="depot:2",
                    atom="stock",
                    text="Cancel count",
                    reading="withdraw",
                    ref="event:depot:1",
                ),
            ],
        }
        request = {"source": source, "proposal": json.dumps(proposal)}
        result = self.request("/api/review", request)["result"]
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["proposed"], "refuted")
        self.assertEqual(result["target_text"]["event:depot:1"], "Inventory count")
        self.assertEqual(result["target_text"]["report:depot:1"], "Out of stock")
        self.assertCountEqual(result["targets"]["depot:2"], ["event:depot:1", "report:depot:1"])

    def test_matching_evidence_text_distinguishes_opposite_claims(self):
        source = 'wire 1 checks\nsource qa pass\nqa:1 + pass "Run 728"\nqa:2 + !pass "Run 728"'
        for i, status in [(1, "refuted"), (2, "supported")]:
            target = f"event:qa:{i}"
            proposal = {
                "format": "premisewire/review/1",
                "goal": "pass",
                "digest": digest(*parse(source)),
                "reports": [
                    dict(id="qa:1", atom="pass", text="Correction", reading="withdraw", ref=target)
                ],
            }
            result = self.request(
                "/api/review", {"source": source, "proposal": json.dumps(proposal)}
            )["result"]
            self.assertEqual(
                result["target_literals"], {"event:qa:1": "pass", "event:qa:2": "!pass"}
            )
            self.assertEqual(result["status"], "conflict")
            self.assertEqual(result["preview"], status)
