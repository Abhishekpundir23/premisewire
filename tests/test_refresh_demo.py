"""Check the late-reply walkthrough against complete capture histories."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import refresh_demo
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge
from premisewire.challenge_binary import pack_challenge
from premisewire.github import compare_runs
from premisewire.refresh import pack_refresh, refresh_seal, unpack_refresh


class RefreshDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = refresh_demo.records()
        cls.cases = {scene["key"]: scene for scene in cls.records}

    def initial(self, name):
        scene = self.cases[name]
        return next(x for x in scene["exchanges"] if x["request"]["claim"] == scene["initial"])

    def test_new_answer_and_proposal_disagree_on_different_fields(self):
        entry = self.initial("pass")
        result = entry["checks"]["current"]["result"]
        self.assertEqual(entry["late"]["outcome"], "superseded")
        self.assertIsNone(entry["late"]["answer"])
        self.assertEqual(result["changed_fields"], ["status"])
        self.assertEqual(result["differences"], ["receipt_current"])
        self.assertEqual(result["answer"], dict(status="supported", receipt_current=False))
        self.assertEqual(result["reused"], [0])
        self.assertEqual(entry["packet"]["ask"], [0, 1])
        self.assertIsNone(entry["packet"]["rows"][0])
        self.assertIsNotNone(entry["packet"]["rows"][1])

    def test_reused_failure_expired_citation_and_corrected_verdict(self):
        failure = self.initial("failure")
        result = failure["checks"]["current"]["result"]
        self.assertEqual(failure["packet"]["rows"], [None])
        self.assertEqual(result["changed_fields"], [])
        self.assertEqual(result["differences"], ["status"])
        self.assertEqual(result["answer"]["status"], "refuted")
        rerun = self.initial("citation")["checks"]["current"]["result"]
        self.assertEqual(rerun["answer"], dict(status="supported", receipt_current=False))
        self.assertEqual(rerun["changed_fields"], ["receipt_current"])
        self.assertEqual(rerun["reused"], [])
        reversal = self.initial("reversal")["checks"]["current"]["result"]
        self.assertEqual(reversal["outcome"], "agree")
        self.assertEqual(reversal["changed_fields"], ["status"])

    def test_every_valid_scope_matches_full_replay_and_an_independent_restart(self):
        for scene in self.records:
            a, b, c, d = scene["captures"]
            ab = compare_runs(a, b)
            ac = compare_runs(a, c)
            self.assertNotEqual(compare_runs(c, d)["kind"], "replay")
            claims = set()
            for item in scene["exchanges"]:
                claim = item["request"]["claim"]
                claims.add(tuple(sorted(claim.items())))
                scope = dict(case_id=scene["key"], fields=sorted(claim))
                self.assertEqual(item["expected"], challenge_seal(a, b, **scope))
                self.assertEqual(item["renewal"], refresh_seal(a, b, c, **scope))
                old = dict(status=b["status"], receipt_current=ab["receipt_current"])
                new = dict(status=c["status"], receipt_current=ac["receipt_current"])
                self.assertEqual(item["earlier"]["answer"], {k: old[k] for k in claim})
                updated = item["checks"]["current"]["result"]
                self.assertEqual(updated["answer"], {k: new[k] for k in claim})
                self.assertEqual(
                    updated["changed_fields"], sorted(k for k in claim if old[k] != new[k])
                )
                self.assertEqual(
                    updated["differences"], sorted(k for k in claim if claim[k] != new[k])
                )
                restart = plan_challenge(a, c, case_id=scene["key"], claim=claim)
                reply = answer_challenge(a, c, restart)
                self.assertEqual(updated["exchange"], dict(request=restart, reply=reply))
                self.assertEqual(
                    item["sizes"]["restart"],
                    len(pack_challenge(restart)) + len(pack_challenge(reply)),
                )
                packet = pack_refresh(item["packet"])
                self.assertEqual(len(packet), item["sizes"]["refresh"])
                self.assertEqual(unpack_refresh(packet), item["packet"])
            self.assertEqual(len(claims), 11)

    def test_missing_or_superseded_evidence_never_publishes_cached_answers(self):
        for scene in self.records:
            _, _, c, d = (cap["fingerprint"] for cap in scene["captures"])
            for item in scene["exchanges"]:
                for name, opening, closing, outcome in (
                    ("missing", None, c, "unavailable"),
                    ("offline", c, None, "unavailable"),
                    ("newer", c, d, "superseded"),
                ):
                    check = item["checks"][name]
                    self.assertEqual((check["opened"], check["latest"]), (opening, closing))
                    result = check["result"]
                    self.assertEqual(result["outcome"], outcome)
                    self.assertIsNone(result["answer"])
                    self.assertIsNone(result["exchange"])
                    for field in ("reused", "changed_fields", "differences"):
                        self.assertEqual(result[field], [])

    def test_rendered_data_is_inert_and_only_fixed_ui_blocks_are_authorized(self):
        data = [
            *self.records,
            {"example": "</script><img src=x>測試 __REFRESH_DATA__ __STYLE_HASH__"},
        ]
        with patch.object(refresh_demo, "records", return_value=data):
            page = refresh_demo.render()
        raw = page.split('<script id="records" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(raw), data)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        for forbidden in ("unsafe-inline", "innerHTML", "<img", "fetch(", "localStorage"):
            self.assertNotIn(forbidden, page)
