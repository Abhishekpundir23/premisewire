"""Reconstruct disputed fields at a receiver without a copy of the later capture."""

import unittest
from copy import deepcopy

from experiments.trial import _inputs, _setup
from premisewire import WireError, canonical
from premisewire.challenge import (
    answer_challenge,
    challenge_disagreement,
    challenge_seal,
    plan_challenge,
    verify_challenge,
)
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import _hash

BOTH = {"status": "supported", "receipt_current": True}


def exchange(key="run-01-1", claim=None):
    case = next(c for c in demo_plan()["cases"] if c["id"] == key)
    before, after = case["before"], case["after"]
    options = dict(case_id=key, claim=BOTH if claim is None else claim)
    request = plan_challenge(before, after, **options)
    reply = answer_challenge(before, after, request)
    seal = challenge_seal(before, after, case_id=key, fields=sorted(options["claim"]))
    return (
        before,
        after,
        request,
        reply,
        dict(**options, expected=seal, latest=after["fingerprint"]),
    )


def resign(before, req, wit):
    # Fake an inconsistent publisher, so the independent sufficiency,
    # continuity and redundancy checks are actually reached.
    req["seal"] = _hash(
        [
            "premisewire/challenge-seal/1",
            req["case"],
            before["fingerprint"],
            _hash(before["receipt"]),
            wit["after"],
            wit["attempt"],
            wit["changed"],
            sorted(req["claim"]),
            req["ask"],
            wit["rows"],
        ]
    )
    wit["request"] = _hash(req)
    return req["seal"]


class Challenges(unittest.TestCase):
    def test_exact_example_and_receiver_needs_no_later_capture(self):
        a, _, q, w, opts = exchange()
        self.assertEqual(q["ask"], [1])
        self.assertEqual(
            q["seal"], "bdc5bfabdbcbf5fa1dcb6c9818f327aae81527b64750f43c838de84dacf45867"
        )
        self.assertEqual(w["changed"], 2)
        self.assertEqual(w["rows"], [[730000111, "completed", "failure"]])
        self.assertNotIn("Tests", canonical([q, w]))
        result = verify_challenge(a, canonical(q) + "\n", canonical(w).encode(), **opts)
        self.assertEqual(
            result,
            dict(
                format="premisewire/resolution/1",
                case=q["case"],
                request=_hash(q),
                outcome="correct",
                answer=dict(status="refuted", receipt_current=False),
                differences=["receipt_current", "status"],
            ),
        )

    def test_same_attempt_progress_need_not_expire_an_earlier_receipt(self):
        a, _, q, w, opts = exchange("run-03-1", dict(status="unknown", receipt_current=True))
        self.assertEqual(w["rows"][0][1:], ["in_progress", None])
        self.assertEqual(verify_challenge(a, q, w, **opts)["outcome"], "agree")
        a, _, q, w, opts = exchange("run-07-1", dict(status="refuted"))
        self.assertEqual((q["ask"], w["rows"]), ([], []))  # unchanged failure
        self.assertEqual(verify_challenge(a, q, w, **opts)["answer"], dict(status="refuted"))
        a, _, q, w, opts = exchange("run-07-1")
        self.assertEqual(q["ask"], [0])  # new fact expires citation
        self.assertFalse(verify_challenge(a, q, w, **opts)["answer"]["receipt_current"])

    def test_partial_rerun_and_no_observations_for_expired_receipt(self):
        a, b, q, w, opts = exchange("run-01-2")
        self.assertEqual(q["ask"], [0, 1])
        self.assertIn([None, "missing", None], w["rows"])
        self.assertEqual(
            verify_challenge(a, q, w, **opts)["answer"],
            dict(status="unknown", receipt_current=False),
        )
        a, b, receipt, proof, opts = exchange("run-01-2", dict(receipt_current=True))
        self.assertEqual((receipt["ask"], proof["rows"]), ([], []))
        self.assertEqual(
            verify_challenge(a, receipt, proof, **opts)["answer"], dict(receipt_current=False)
        )
        self.assertNotEqual(q["seal"], receipt["seal"])
        other = plan_challenge(a, b, case_id=q["case"], claim=dict(receipt_current=False))
        self.assertEqual(other["seal"], receipt["seal"])
        with self.assertRaises(WireError):
            verify_challenge(a, other, proof, **(opts | dict(claim=other["claim"])))

    def test_same_capture_replay_and_same_answer_after_rerun(self):
        a, _, _, _, _ = exchange("run-02-2")
        kw = dict(case_id="replay", claim=BOTH)
        q = plan_challenge(a, a, **kw)
        w = answer_challenge(a, a, q)
        self.assertEqual((q["ask"], w["changed"]), ([], 0))
        self.assertEqual(
            verify_challenge(a, q, w, expected=q["seal"], latest=a["fingerprint"], **kw)["outcome"],
            "agree",
        )
        a, _, q, w, opts = exchange("run-02-2")
        self.assertEqual(verify_challenge(a, q, w, **opts)["differences"], ["receipt_current"])

    def test_late_and_missing_heads_withhold_even_a_previously_correct_answer(self):
        a, b, q, w, opts = exchange("run-01-1", dict(status="refuted"))
        other = demo_plan()["cases"][1]
        self.assertEqual(other["before"], b)
        self.assertEqual(verify_challenge(a, q, w, **opts)["outcome"], "agree")
        for latest, expected in (
            (None, "unavailable"),
            (other["after"]["fingerprint"], "superseded"),
        ):
            settings = opts | dict(latest=latest)
            stale = verify_challenge(a, q, w, **settings)
            self.assertEqual(
                (stale["outcome"], stale["answer"], stale["differences"]), (expected, None, [])
            )
            with self.assertRaises(WireError):
                verify_challenge(a, q, w | dict(rows=[]), **settings)

    def test_expected_case_and_local_proposal_prevent_substitution(self):
        a, b, q, w, opts = exchange()
        for bad in (
            dict(case_id="other"),
            dict(claim={"status": "refuted"}),
            dict(claim=BOTH | dict(receipt_current=1)),
            dict(expected="0" * 64),
            dict(expected=w["request"]),
            dict(latest=""),
            dict(latest=123),
        ):
            with self.assertRaises(WireError):
                verify_challenge(a, q, w, **(opts | bad))
        for before in (b, a | dict(fingerprint="0" * 64), a | dict(receipt=b["receipt"])):
            with self.assertRaises(WireError):
                verify_challenge(before, q, w, **opts)
        with self.assertRaises(WireError):
            answer_challenge(b, a, q)
        with self.assertRaises(WireError):
            answer_challenge(a, b | dict(status="supported"), q)

    def test_request_and_reply_fields_are_not_advisory(self):
        a, b, q, w, opts = exchange()
        for bad in [
            q | dict(ask=ask) for ask in ([], [True], [-1], [1, 1], [0, 1], [2, 1], [16], [[1]])
        ] + [
            q | dict(extra=None),
            q | dict(format="bad"),
            q | dict(case="a"),
            q | dict(seal="a" * 64),
        ]:
            with self.assertRaises(WireError):
                answer_challenge(a, b, bad)
            with self.assertRaises(WireError):
                verify_challenge(a, bad, w, **opts)
        for changes in (
            dict(changed=True),
            dict(changed=0),
            dict(after="a" * 64),
            dict(attempt=2),
            dict(rows=[]),
            dict(rows=[w["rows"][0][:2] + ["success"]]),
            dict(request="0" * 64),
            dict(format="other"),
            dict(extra=None),
        ):
            with self.assertRaises(WireError):
                verify_challenge(a, q, w | changes, **opts)

    def test_insufficient_or_redundant_evidence_rejected_even_if_resealed(self):
        a, b, q, w, opts = exchange("run-01-2")
        q["ask"].pop()
        w["rows"].pop()
        opts["expected"] = resign(a, q, w)
        with self.assertRaisesRegex(WireError, "insufficient"):
            verify_challenge(a, q, w, **opts)
        a, b, q, w, opts = exchange("run-05-1")
        self.assertEqual(q["ask"], [0])
        q["ask"].append(1)
        job = b["jobs"]["Tests"]
        w["rows"].append([job["id"], job["status"], job["conclusion"]])
        opts["expected"] = resign(a, q, w)
        with self.assertRaisesRegex(WireError, "redundant"):
            verify_challenge(a, q, w, **opts)

    def test_invalid_observations_rejected_despite_matching_hashes(self):
        a, _, q, original, opts = exchange()
        for delta in (
            dict(attempt=False),
            dict(changed=4),
            dict(changed=3),
            dict(changed=0),
            dict(rows=[]),
            dict(rows=[[None, "missing", None]]),
            dict(rows=[[1, "queued", "success"]]),
            dict(rows=[[True, "completed", "success"]]),
            dict(rows=[[730000111, "queued", None]]),
            dict(rows=[[730000111, "in_progress", None]]),
            dict(rows=[[730000110, "completed", "success"]]),
            dict(after=a["fingerprint"]),
        ):
            w = original | delta
            opts["expected"] = resign(a, q, w)
            with self.subTest(delta=delta), self.assertRaises(WireError):
                verify_challenge(a, q, w, **opts)

    def test_only_canonical_wire_packets_and_well_typed_proposals(self):
        a, b, q, w, opts = exchange()
        for claim in (
            {},
            None,
            {"status": None},
            {"status": "pass"},
            {"receipt_current": "false"},
            {"receipt_current": 0},
            {"status": "supported", "other": True},
        ):
            with self.assertRaises(WireError):
                plan_challenge(a, b, case_id="valid", claim=claim)
        for fields in ([], None, "status", ["status", "status"], ["other"], [["status"]]):
            with self.assertRaises(WireError):
                challenge_seal(a, b, case_id="valid", fields=fields)
        for obj in [q, w]:
            s = canonical(obj)
            for bad in (
                s + "\n\n",
                s + "\r\n",
                " " + s,
                '{"ask":[],' + s[1:],
                b"\xff",
                b"x" * 16385,
                None,
                [],
                {"value": float("nan")},
            ):
                with self.assertRaises(WireError):
                    verify_challenge(a, bad if obj is q else q, bad if obj is w else w, **opts)

    def test_trial_bridge_sends_only_disputed_fields_from_the_latest_answers(self):
        frozen, d, tasks, template, proposals = _setup()
        forms = _inputs(tasks, template, proposals, "attrition")["responses"]
        kw = dict(expected=d["digest"], responses=forms, case_id="run-09-1", side="manual")
        copy = deepcopy(forms)
        q = challenge_disagreement(frozen, d, **kw)
        self.assertEqual(q["claim"], {"receipt_current": True})
        self.assertEqual(forms, copy)
        peer = challenge_disagreement(frozen, d, **(kw | dict(side="assisted")))
        self.assertEqual(peer["claim"], {"receipt_current": False})
        self.assertEqual(peer["seal"], q["seal"])
        for change in (
            dict(case_id="run-01-1"),
            dict(case_id="run-06-2"),
            dict(case_id="run-10-1"),
            dict(side="peer"),
            dict(responses=[forms[0]]),
            dict(expected="e" * 64),
        ):
            with self.assertRaises(WireError):
                challenge_disagreement(frozen, d, **(kw | change))
