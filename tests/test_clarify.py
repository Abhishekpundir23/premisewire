"""Clarification chooses a proposal. Only a fresh, confirmed turn can read evidence."""

import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
from threading import Barrier, Event

from premisewire import WireError, canonical
from premisewire.clarify import Clarification, clarification_reply
from premisewire.pilot_demo import demo_plan


def malformed(record):
    raw = canonical(record)
    yield from (
        None,
        [],
        False,
        "[]",
        b"\xff",
        "\ud800",
        b"\xef\xbb\xbf" + raw.encode(),
        raw + " ",
        raw + "\r\n",
        raw + "\n\n",
        '{"format":"' + record["format"] + '",' + raw[1:],
        "x" * 513,
        "é" * 257,
        dict(record, grant="both"),
        dict(record, confirmed="both"),
        dict(record, format=record["format"] + "0"),
    )
    for key in record:
        yield {k: v for k, v in record.items() if k != key}


class ClarificationTest(unittest.TestCase):
    def setUp(self):
        pair = demo_plan()["cases"][3]
        self.a, self.b = pair["before"], pair["after"]
        self.pin = self.a["fingerprint"]
        self.head = self.b["fingerprint"]
        self.calls = []

    def start(self, **overrides):
        params = dict(
            case_id="paper",
            baseline=self.pin,
            observed=self.head,
            turn="round-1",
            anchor="status",
            mode="focused",
        )
        return Clarification(**(params | overrides))

    def load(self):
        self.calls.append("load")
        return self.a, self.b

    def latest(self):
        self.calls.append("latest")
        return self.head

    def finish(self, turn, reply, **overrides):
        defaults = dict(
            state="active", confirmed="status", grant="both", load=self.load, latest=self.latest
        )
        return turn.finish(reply, **(defaults | overrides))

    def consumed(self, turn):
        calls = self.calls.copy()
        with self.assertRaisesRegex(WireError, "consumed"):
            self.finish(turn, clarification_reply(turn.question, "clarify"))
        self.assertEqual(self.calls, calls)

    def test_selected_fields_require_matching_confirmation_and_full_permission(self):
        fields = {"status": {"status": "supported"}, "receipt": {"receipt_current": False}}
        fields["both"] = fields["status"] | fields["receipt"]
        direct = (*fields, "clarify")
        for anchor, mode in product(("status", "receipt"), ("focused", "direct")):
            other = "receipt" if anchor == "status" else "status"
            choices = (
                dict(keep=anchor, add="both", switch=other, clarify="clarify")
                if mode == "focused"
                else {k: k for k in direct}
            )
            for (choice, wanted), confirmed, grant in product(
                choices.items(), direct, (*fields, "none")
            ):
                with self.subTest(
                    anchor=anchor, mode=mode, choice=choice, confirmed=confirmed, grant=grant
                ):
                    turn = self.start(anchor=anchor, mode=mode)
                    reply = clarification_reply(turn.question, choice)
                    self.calls.clear()
                    result = self.finish(turn, reply, confirmed=confirmed, grant=grant)
                    if wanted == "clarify":
                        outcome = "clarify"
                    elif wanted != confirmed:
                        outcome = "mismatch"
                    elif grant not in (wanted, "both"):
                        outcome = "denied"
                    else:
                        outcome = "answered"
                    answer = fields[wanted] if outcome == "answered" else None
                    self.assertEqual(result, dict(outcome=outcome, answer=answer))
                    self.assertEqual(self.calls, ["load", "latest"] if answer else [])
                    self.consumed(turn)

    def test_nonactive_state_wins_even_over_an_old_acceptable_reply(self):
        for state, received in product(
            ("cancelled", "unsupported", "replaced", "skipped"), (True, False)
        ):
            with self.subTest(state=state, received=received):
                turn = self.start()
                wire = clarification_reply(turn.question, "keep") if received else None
                self.assertEqual(
                    self.finish(turn, wire, state=state), dict(outcome=state, answer=None)
                )
                self.consumed(turn)
        self.assertFalse(self.calls)

    def test_invalid_host_context_never_reopens_turn(self):
        for options in (
            dict(state="open"),
            dict(state=None),
            dict(state=True),
            dict(state=[]),
            dict(confirmed=None),
            dict(confirmed="keep"),
            dict(grant="clarify"),
            dict(grant=True),
            dict(load=None),
            dict(latest=None),
        ):
            turn = self.start()
            with self.subTest(options=options), self.assertRaises(WireError):
                self.finish(turn, clarification_reply(turn.question, "keep"), **options)
            self.consumed(turn)
        self.assertFalse(self.calls)

    def test_canonical_binding_and_copy_of_question(self):
        turn = self.start()
        question = turn.question
        self.assertEqual(
            question,
            dict(
                format="premisewire/clarify/1",
                case="paper",
                baseline=self.pin,
                observed=self.head,
                turn="round-1",
                anchor="status",
                mode="focused",
            ),
        )
        raw = canonical(question).encode()
        expected = dict(
            format="premisewire/clarify-reply/1", question=sha256(raw).hexdigest(), choice="keep"
        )
        for wire in (question, raw, raw.decode(), raw + b"\n"):
            self.assertEqual(clarification_reply(wire, "keep"), expected)
        question["anchor"] = "receipt"
        self.assertEqual(turn.question["anchor"], "status")
        self.assertEqual(
            self.finish(turn, canonical(expected) + "\n"),
            dict(outcome="answered", answer=dict(status="supported")),
        )

    def test_wrong_question_identity_even_when_choice_valid_for_both_modes(self):
        for change in (
            dict(turn="round-2"),
            dict(anchor="receipt"),
            dict(mode="direct"),
            dict(case_id="other"),
            dict(baseline=self.head),
            dict(observed=self.pin),
        ):
            turn = self.start()
            reply = clarification_reply(self.start(**change).question, "clarify")
            with self.subTest(change=change), self.assertRaises(WireError):
                self.finish(turn, reply)
            self.consumed(turn)
        self.assertFalse(self.calls)

    def test_invalid_question_or_choice(self):
        for options in (
            dict(turn="Round"),
            dict(turn="a" * 49),
            dict(case_id="bad case"),
            dict(baseline="0" * 63),
            dict(observed="0" * 63),
            dict(observed=None),
            dict(anchor="both"),
            dict(mode="menu"),
            dict(mode=[]),
        ):
            with self.subTest(options=options), self.assertRaises(WireError):
                self.start(**options)
        q = self.start().question
        for value in malformed(q):
            with self.subTest(value=value), self.assertRaises(WireError):
                clarification_reply(value, "keep")
        for mode, invalid in [("direct", "switch"), ("focused", "receipt")]:
            q = self.start(mode=mode).question
            for choice in (invalid, "cancelled", "", 1, True, [], None):
                with self.subTest(mode=mode, choice=choice), self.assertRaises(WireError):
                    clarification_reply(q, choice)

    def test_bad_reply_consumes_turn_before_lookup(self):
        valid = clarification_reply(self.start().question, "keep")
        for wire in (
            *malformed(valid),
            dict(valid, choice="status"),
            dict(valid, choice=True),
            dict(valid, question="0" * 64),
            dict(valid, choice=[]),
            dict(valid, state="active"),
        ):
            turn = self.start()
            with self.subTest(wire=wire), self.assertRaises(WireError):
                self.finish(turn, wire)
            self.consumed(turn)
        self.assertFalse(self.calls)

    def test_unavailable_or_changed_head_withholds_result(self):
        for head, outcome in ((None, "unavailable"), (self.pin, "superseded")):
            with self.subTest(outcome=outcome):
                self.head = self.b["fingerprint"]
                turn = self.start()
                reply = clarification_reply(turn.question, "keep")
                self.head = head
                self.calls.clear()
                self.assertEqual(self.finish(turn, reply), dict(outcome=outcome, answer=None))
                self.assertEqual(self.calls, ["load", "latest"])
                self.consumed(turn)

    def test_new_capture_before_load_or_during_confirmation_is_superseded(self):
        first, second = demo_plan()["cases"][2:4]
        a, b, c = first["before"], first["after"], second["after"]
        self.assertEqual(b, second["before"])
        self.assertEqual(b["status"], c["status"])
        self.assertNotEqual(b["fingerprint"], c["fingerprint"])
        for loaded, observed in ((c, c), (b, c), (c, b)):
            with self.subTest(loaded=loaded["fingerprint"], observed=observed["fingerprint"]):
                turn = self.start(baseline=a["fingerprint"], observed=b["fingerprint"])
                reply = clarification_reply(turn.question, "add")
                self.a, self.b, self.head = a, loaded, observed["fingerprint"]
                self.calls.clear()
                self.assertEqual(
                    self.finish(turn, reply, confirmed="both"),
                    dict(outcome="superseded", answer=None),
                )
                self.assertEqual(self.calls, ["load", "latest"])
                self.consumed(turn)

    def test_invalid_capture_or_observation_consumes_turn(self):
        for change in (dict(load=lambda: (self.b, self.a)), dict(latest=lambda: "bad")):
            turn = self.start()
            with self.subTest(change=change), self.assertRaises(WireError):
                self.finish(turn, clarification_reply(turn.question, "keep"), **change)
            self.consumed(turn)
        self.assertEqual(self.calls, ["load"])

    def test_callbacks_cannot_reenter_and_exceptions_consume_turn(self):
        def reenter():
            self.consumed(turn)
            raise OSError("store offline")

        for reader in ("load", "latest"):
            turn = self.start()
            with self.subTest(reader=reader), self.assertRaisesRegex(OSError, "store offline"):
                self.finish(turn, clarification_reply(turn.question, "keep"), **{reader: reenter})
            self.consumed(turn)
        self.assertEqual(self.calls, ["load"])

    def test_competing_replies_have_one_winner_before_evidence_returns(self):
        turn = self.start()
        reply = clarification_reply(turn.question, "keep")
        # Keep the winner inside load until all other finish calls have failed.
        start = Barrier(6, timeout=10)
        losers = Barrier(6, timeout=10)
        release = Event()

        def load():
            self.assertTrue(release.wait(timeout=15))
            return self.load()

        def attempt():
            start.wait()
            try:
                return self.finish(turn, reply, load=load)
            except WireError as exc:
                self.assertIn("consumed", str(exc))
                losers.wait()
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            attempts = [pool.submit(attempt) for _ in range(6)]
            try:
                losers.wait()
            finally:
                release.set()
            results = [f.result(timeout=10) for f in attempts]
        self.assertEqual(results.count(None), 5)
        self.assertIn(dict(outcome="answered", answer={"status": "supported"}), results)
        self.assertEqual(self.calls, ["load", "latest"])
        self.consumed(turn)

    def test_cli_reply_stdin_produces_bound_wire_or_no_output_on_error(self):
        for mode, choice in (("focused", "switch"), ("direct", "receipt")):
            turn = self.start(mode=mode)
            data = canonical(turn.question).encode() + b"\n"
            command = [sys.executable, "-m", "premisewire", "scope", "reply"]
            result = subprocess.run(
                [*command, choice, "-"], input=data, capture_output=True, timeout=10
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = clarification_reply(turn.question, choice)
            self.assertEqual(result.stdout, (canonical(expected) + "\n").encode())
            self.assertEqual(
                self.finish(turn, result.stdout, confirmed="receipt"),
                dict(outcome="answered", answer={"receipt_current": False}),
            )
        for choice, raw in (("keep", data), ("receipt", data + b"\n"), ("receipt", b" " * 513)):
            result = subprocess.run(
                [*command, choice, "-"], input=raw, capture_output=True, timeout=10
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse(result.stdout)
