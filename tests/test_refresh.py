"""New evidence must stand on its own, including when the answer stays the same."""

import unittest
from copy import deepcopy
from unittest.mock import Mock

from experiments.challenge import _capture
from premisewire import WireError, canonical
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge
from premisewire.github import compare_runs
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import _hash
from premisewire.refresh import (
    pack_refresh,
    refresh_challenge,
    refresh_seal,
    unpack_refresh,
    verify_refresh,
)


def pilot(n):
    key = f"run-{n:02}-1"
    cases = {c["id"]: c for c in demo_plan()["cases"]}
    return key, cases[key]["before"], cases[key]["after"], cases[key[:-1] + "2"]["after"]


def prepare(key, a, b, c, claim=None):
    if claim is None:
        claim = {"status": a["status"], "receipt_current": True}
    opts = dict(case_id=key, claim=claim)
    request = plan_challenge(a, b, **opts)
    reply = answer_challenge(a, b, request)
    packet = refresh_challenge(a, b, c, request)
    pins = dict(case_id=key, fields=list(claim))
    opts.update(
        expected=challenge_seal(a, b, **pins),
        renewal=refresh_seal(a, b, c, **pins),
        opened=c["fingerprint"],
        latest=c["fingerprint"],
    )
    return (a, request, reply, packet), opts


class Refresh(unittest.TestCase):
    def test_changed_since_review_and_disagreement_with_claim_have_distinct_meanings(self):
        args, opts = prepare(*pilot(1))
        result = verify_refresh(*args, **opts)
        self.assertEqual(result["changed_fields"], ["status"])
        self.assertEqual(result["differences"], ["receipt_current"])
        self.assertEqual(result["answer"], {"status": "unknown", "receipt_current": False})
        self.assertEqual(result["outcome"], "correct")
        args, opts = prepare(*pilot(1), claim={"status": "unknown"})
        result = verify_refresh(*args, **opts)
        self.assertEqual(result["outcome"], "agree")
        self.assertEqual(result["changed_fields"], ["status"])
        self.assertEqual(result["differences"], [])

    def test_same_verdict_new_receipt_and_same_answers_new_evidence(self):
        args, opts = prepare(*pilot(2))
        result = verify_refresh(*args, **opts)
        self.assertEqual(result["changed_fields"], ["receipt_current"])
        self.assertEqual(result["answer"], {"status": "supported", "receipt_current": False})
        args, opts = prepare(*pilot(5))
        result = verify_refresh(*args, **opts)
        self.assertFalse(result["changed_fields"])
        self.assertFalse(result["reused"])
        self.assertNotEqual(result["exchange"]["request"]["seal"], opts["expected"])
        self.assertNotEqual(result["exchange"]["reply"]["rows"], args[2]["rows"])

    def test_reconstruction_equals_full_restart_and_is_chainable(self):
        a, b, c, d = [
            _capture(31, 1, states)
            for states in (
                ["queued", "queued", "queued"],
                ["success", "queued", "queued"],
                ["success", "success", "queued"],
                ["success", "success", "success"],
            )
        ]
        args, opts = prepare("rolling", a, b, c)
        snapshot = deepcopy(args)
        result = verify_refresh(*args, **opts)
        self.assertEqual(args, snapshot)
        self.assertEqual(result["reused"], [0])
        self.assertIsNone(args[3]["rows"][0])
        self.assertEqual(result["exchange"]["reply"]["rows"][0], args[2]["rows"][0])
        for start, end, reused in ((b, c, [0]), (c, d, [0, 1])):
            proof = result["exchange"]
            self.assertEqual(result["reused"], reused)
            q = plan_challenge(a, end, case_id="rolling", claim=opts["claim"])
            self.assertEqual(proof, {"request": q, "reply": answer_challenge(a, end, q)})
            self.assertEqual(result["answer"]["status"], end["status"])
            self.assertEqual(
                result["answer"]["receipt_current"], compare_runs(a, end)["receipt_current"]
            )
            self.assertNotEqual(start["fingerprint"], result["after"])
            if end == c:
                packet = refresh_challenge(a, c, d, proof["request"])
                opts.update(
                    expected=proof["request"]["seal"],
                    renewal=refresh_seal(a, c, d, case_id="rolling"),
                    opened=d["fingerprint"],
                    latest=d["fingerprint"],
                )
                result = verify_refresh(a, proof["request"], proof["reply"], packet, **opts)
        self.assertEqual(result["changed_fields"], ["status"])

    def test_canonical_input_and_reordered_capture_map(self):
        args, opts = prepare(*pilot(6))
        a, q, reply, packet = args
        expected = verify_refresh(*args, **opts)
        unordered = a | {"jobs": dict(reversed(list(a["jobs"].items())))}
        refreshed = verify_refresh(
            unordered,
            canonical(q),
            canonical(reply).encode(),
            (canonical(packet) + "\n").encode(),
            **opts,
        )
        self.assertEqual(refreshed, expected)
        self.assertEqual(expected["reused"], [0])
        for wire in [
            canonical(packet) + " ",
            canonical(packet) + "\n\n",
            b"\xff",
            b" " * 16385,
            '{"rows":[],' + canonical(packet)[1:],
            pack_refresh(packet),
        ]:
            with self.subTest(wire=str(wire)[:15]), self.assertRaises(WireError):
                verify_refresh(a, q, reply, wire, **opts)

    def test_missing_row_is_distinct_from_a_reuse_marker(self):
        a = _capture(21, 1, ["success", "success"])
        b = _capture(21, 2, ["missing", "queued"])
        c = _capture(21, 2, ["missing", "success"])
        args, opts = prepare("missing", a, b, c)
        self.assertEqual(args[2]["rows"][0], [None, "missing", None])
        self.assertIsNone(args[3]["rows"][0])
        result = verify_refresh(*args, **opts)
        self.assertEqual(result["answer"]["status"], "unknown")
        self.assertEqual(result["exchange"]["reply"]["rows"][0], [None, "missing", None])

    def test_early_and_late_loss_withhold_every_dependent_field(self):
        args, opts = prepare(*pilot(3))
        current, other = opts["opened"], args[2]["after"]
        for first, last, state in (
            (current, other, "superseded"),
            (other, current, "superseded"),
            (other, other, "superseded"),
            (None, current, "unavailable"),
            (current, None, "unavailable"),
            (None, None, "unavailable"),
            (None, other, "unavailable"),
            (other, None, "unavailable"),
        ):
            reader = Mock(return_value=last)
            result = verify_refresh(*args, **(opts | dict(opened=first, latest=reader)))
            reader.assert_called_once_with()
            self.assertEqual(
                result,
                dict(
                    format="premisewire/recheck/1",
                    case=opts["case_id"],
                    request=args[2]["request"],
                    after=current,
                    outcome=state,
                    answer=None,
                    differences=[],
                    changed_fields=[],
                    reused=[],
                    exchange=None,
                ),
            )

        def failed_reader():
            raise OSError("observation failed")

        with self.assertRaises(OSError):
            verify_refresh(*args, **(opts | dict(latest=failed_reader)))

    def test_wrong_target_field_policy_pins_and_messages_rejected_even_offline(self):
        args, opts = prepare(*pilot(6))
        for change in [
            dict(renewal="0" * 64),
            dict(expected="1" * 64),
            dict(case_id="different"),
            dict(claim={"status": "refuted"}),
            dict(opened=""),
            dict(latest=False),
            dict(latest=lambda: b""),
            dict(latest=lambda: "x" * 64),
        ]:
            with self.subTest(change=change), self.assertRaises(WireError):
                verify_refresh(*args, **(opts | dict(opened=None, latest=None) | change))
        for i, changes in [
            (1, {"ask": []}),
            (2, {"rows": []}),
            (3, {"attempt": True}),
            (3, {"changed": False}),
            (3, {"after": args[2]["after"]}),
            (3, {"request": "f" * 64}),
            (3, {"rows": [None, None]}),
            (3, {"rows": [args[2]["rows"][0], args[3]["rows"][1]]}),
            (3, {"extra": 1}),
            (3, {"ask": [1, 0]}),
        ]:
            test = list(args)
            test[i] = test[i] | changes
            reader = Mock(return_value=None)
            with self.subTest(changes=changes), self.assertRaises(WireError):
                verify_refresh(*test, **(opts | dict(opened=None, latest=reader)))
            reader.assert_not_called()

    def test_cannot_borrow_undisclosed_job_or_same_result_from_another_attempt(self):
        args, opts = prepare(*pilot(1))
        a, q, w, p = args
        for rows in [[None, p["rows"][1]], [p["rows"][0], None]]:
            with self.assertRaises(WireError):
                verify_refresh(a, q, w, p | {"rows": rows}, **opts)
        another_name = plan_challenge(a, pilot(1)[2], case_id="another", claim=opts["claim"])
        with self.assertRaises(WireError):
            refresh_challenge(*pilot(1)[1:], another_name | {"seal": q["seal"]})

    def test_two_individually_valid_proofs_can_contradict_each_other(self):
        # Simulate an observer that failed to check B -> C. Both A -> B and A -> C
        # are valid. Even a matching renewal cannot excuse visible regression.
        a = _capture(53, 1, ["queued", "queued"])
        variants = [
            (_capture(53, 1, ["success", "queued"]), _capture(53, 1, ["in_progress", "queued"])),
            (_capture(53, 1, ["in_progress", "queued"]), _capture(53, 1, ["queued", "success"])),
            (_capture(53, 3, ["success", "success"]), _capture(53, 2, ["success", "success"])),
        ]
        for b, c in variants:
            opts = dict(case_id="linked", claim={"status": "unknown"})
            q = plan_challenge(a, b, **opts)
            w = answer_challenge(a, b, q)
            with self.assertRaises(WireError):
                refresh_seal(a, b, c, case_id="linked", fields=["status"])
            with self.assertRaises(WireError):
                refresh_challenge(a, b, c, q)
            q2 = plan_challenge(a, c, **opts)
            w2 = answer_challenge(a, c, q2)
            packet = w2 | dict(format="premisewire/refresh/1", request=w["request"], ask=q2["ask"])
            renewal = _hash(["premisewire/refresh-seal/1", q["seal"], q2["seal"]])
            with self.assertRaisesRegex(WireError, "within attempt|attempt order"):
                verify_refresh(
                    a,
                    q,
                    w,
                    packet,
                    **opts,
                    expected=q["seal"],
                    renewal=renewal,
                    opened=c["fingerprint"],
                    latest=c["fingerprint"],
                )

    def test_identical_first_two_inputs_are_allowed_but_target_must_be_new(self):
        key, a, b, c = pilot(1)
        args, opts = prepare(key, a, a, c)
        self.assertEqual(verify_refresh(*args, **opts)["answer"]["status"], c["status"])
        for target in (a, b, pilot(2)[3]):
            with self.assertRaises(WireError):
                refresh_seal(a, b, target, case_id=key)

    def test_hidden_change_mask_cannot_lose_a_job_that_appeared(self):
        a = _capture(54, 1, ["missing", "queued"])
        b = _capture(54, 2, ["success", "queued"])
        c = _capture(54, 2, ["missing", "success"])
        opts = dict(case_id="hidden", claim={"receipt_current": True})
        q = plan_challenge(a, b, **opts)
        w = answer_challenge(a, b, q)
        self.assertEqual(q["ask"], [])
        q2 = plan_challenge(a, c, **opts)
        w2 = answer_challenge(a, c, q2)
        packet = w2 | dict(format="premisewire/refresh/1", request=w["request"], ask=q2["ask"])
        renewal = _hash(["premisewire/refresh-seal/1", q["seal"], q2["seal"]])
        with self.assertRaisesRegex(WireError, "reverted"):
            verify_refresh(
                a,
                q,
                w,
                packet,
                **opts,
                expected=q["seal"],
                renewal=renewal,
                opened=c["fingerprint"],
                latest=c["fingerprint"],
            )


class RefreshBinary(unittest.TestCase):
    def test_published_vector_and_every_truncation(self):
        args, opts = prepare(*pilot(1))
        frame = bytes.fromhex(
            "505752315c00900da61badc499a7a3c55b93fa9f698af96a41e167a044dab97708ad2deb"
            "084ef652905913b29f22693b4c2a46a718775195fb18c89428a92e3b39200255"
            "00000000000000020003000300000006000000002b82eaf9"
        )
        self.assertEqual(pack_refresh(args[3]), frame)
        self.assertEqual(unpack_refresh(frame), args[3])
        self.assertEqual(
            opts["renewal"], "ea9e223ce547a6e9c6cba2bb66fe217c5074f01eabc450d3f4b23988df9aa409"
        )
        for i in range(len(frame)):
            with self.assertRaises(WireError):
                unpack_refresh(frame[:i])
        for bad in (
            b"PWQ1" + frame[4:],
            frame + b"\x00",
            frame[:76] + b"\x00\x01" + frame[78:],
            frame[:80] + b"\x00\x04" + frame[82:],
            frame[:82] + b"\x49",
            b"x" * 16385,
        ):
            with self.assertRaises(WireError):
                unpack_refresh(bad)

    def test_maximum_mask_all_references_and_zero_rows(self):
        args, _ = prepare(*pilot(6))
        for size in (0, 1, 16):
            packet = args[3] | dict(
                changed=(1 << size) - 1, ask=list(range(size)), rows=[None] * size
            )
            self.assertEqual(len(pack_refresh(packet)), 82)
            self.assertEqual(unpack_refresh(pack_refresh(packet)), packet)

    def test_structural_validation_is_separate_from_evidence(self):
        args, opts = prepare(*pilot(6))
        for change in (
            dict(ask=[True, 1]),
            dict(ask=[0, 16]),
            dict(changed=65536),
            dict(rows=[]),
            dict(ask=[0, 0]),
            dict(attempt=2**53),
            dict(rows=[[], []]),
        ):
            with self.assertRaises(WireError):
                pack_refresh(args[3] | change)
        packet = args[3] | {"rows": [None, None]}
        self.assertEqual(unpack_refresh(pack_refresh(packet)), packet)
        with self.assertRaises(WireError):
            verify_refresh(*args[:3], packet, **opts)
