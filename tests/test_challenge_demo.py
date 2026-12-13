"""Check the offline challenge replay against full captures and packed messages."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import challenge_demo
from premisewire import canonical
from premisewire.challenge import challenge_seal, verify_challenge
from premisewire.challenge_binary import unpack_challenge
from premisewire.github import compare_runs


class ChallengeDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = challenge_demo.records()
        cls.cases = cls.data["cases"]
        cls.captures = cls.data["captures"]

    def initial(self, name):
        case = self.cases[name]
        return next(x for x in case["exchanges"] if x["request"]["claim"] == case["initial"])

    def test_initial_questions_expose_different_amounts_of_evidence(self):
        failure = self.initial("failure")
        self.assertEqual(failure["request"]["ask"], [0])
        self.assertEqual(failure["witness"]["changed"], 15)
        self.assertEqual(failure["witness"]["rows"][0][2], "failure")
        self.assertEqual(
            failure["results"]["same"]["answer"], dict(status="refuted", receipt_current=False)
        )
        again = self.initial("repeat")
        self.assertEqual(again["request"]["ask"], [])
        self.assertEqual(again["witness"]["rows"], [])
        self.assertEqual(again["results"]["same"]["answer"], dict(receipt_current=False))
        partial = self.initial("partial")
        self.assertEqual(partial["request"]["ask"], [0, 1, 2, 3])
        self.assertEqual(partial["witness"]["rows"][1], [None, "missing", None])
        self.assertEqual(partial["results"]["same"]["answer"], dict(status="unknown"))

    def test_activity_and_decisive_results_in_the_same_attempt(self):
        for event, status, current in (("start", "unknown", True), ("finish", "supported", False)):
            example = self.initial(event)
            self.assertEqual(example["request"]["ask"], [1])
            self.assertEqual(example["witness"]["changed"], 2)
            self.assertEqual(
                example["results"]["same"]["answer"], dict(status=status, receipt_current=current)
            )

    def test_every_scoped_answer_matches_full_replay_and_checks_freshness(self):
        for key, case in self.cases.items():
            before, after, later = (self.captures[name] for name in case["history"])
            change = compare_runs(before, after)
            self.assertNotEqual(compare_runs(after, later)["kind"], "replay")
            actual = dict(status=after["status"], receipt_current=change["receipt_current"])
            claims = set()
            for exchange in case["exchanges"]:
                request = exchange["request"]
                claim = request["claim"]
                claims.add(canonical(claim))
                anchor = challenge_seal(before, after, case_id=key, fields=sorted(claim))
                self.assertEqual(exchange["trusted_seal"], anchor)
                checked = exchange["results"]["same"]
                self.assertEqual(checked["answer"], {k: actual[k] for k in claim})
                different = sorted(k for k in claim if actual[k] != claim[k])
                self.assertEqual(checked["differences"], different)
                self.assertEqual(checked["outcome"], "correct" if different else "agree")
                for mode, outcome, pin in (
                    ("newer", "superseded", later["fingerprint"]),
                    ("offline", "unavailable", None),
                ):
                    result = exchange["results"][mode]
                    self.assertEqual(result["outcome"], outcome)
                    self.assertIsNone(result["answer"])
                    self.assertEqual(result["differences"], [])
                    self.assertEqual(
                        result,
                        verify_challenge(
                            before,
                            request,
                            exchange["witness"],
                            case_id=key,
                            claim=claim,
                            expected=anchor,
                            latest=pin,
                        ),
                    )
            self.assertEqual(len(claims), 11)

    def test_wire_sizes_and_hex_displays_describe_the_same_packets(self):
        for case in self.cases.values():
            after = self.captures[case["history"][1]]
            for exchange in case["exchanges"]:
                sizes = exchange["bytes"]
                self.assertEqual(sizes["after"], len(canonical(after).encode()))
                total = 0
                for key in ("request", "witness"):
                    packed = bytes.fromhex(exchange["hex"][key])
                    self.assertEqual(unpack_challenge(packed), exchange[key])
                    self.assertEqual(sizes[key], len(canonical(exchange[key]).encode()))
                    total += len(packed)
                self.assertEqual(sizes["binary"], total)

    def test_offline_document_preserves_records_without_injecting_markup(self):
        data = self.data | {"test": "</script><img src=x>測試 __RECORDS__ __SCRIPT_HASH__"}
        with patch.object(challenge_demo, "records", return_value=data):
            page = challenge_demo.render()
        raw = page.split('<script id="records" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(raw), data)
        self.assertEqual(page.count("</script>"), 2)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            expected = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{expected}'", page)
        self.assertIn("default-src 'none'", page)
        for token in ("unsafe-inline", "innerHTML", "<img", "fetch(", "localStorage"):
            self.assertNotIn(token, page)
