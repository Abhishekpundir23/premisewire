"""Release policy preflight on synthetic facts. No OPA installation required."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import Mock, patch

from experiments.contracts.scenarios import PINS, files, fixture
from integrations.opa.adapter import GOALS
from integrations.opa.preflight import inspect_pair, main
from premisewire import WireError, canonical
from premisewire.interval_policy import MAX_POLICY
from premisewire.review_contract import MAX_REGO


class Preflight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = files()

    def pair(self, wire="v1", rego="v1"):
        left, right = PINS[wire]["wire"], PINS[rego]["rego"]
        return dict(wire=self.store[left], rego=self.store[right], wire_pin=left, rego_pin=right)

    def test_match_allows_an_auxiliary_wire_rule(self):
        args = self.pair()
        args["wire"] += b"rule extra notify.qa <- review.required\n"
        args["wire_pin"] = sha256(args["wire"]).hexdigest()
        evaluate = Mock(side_effect=fixture)
        report = inspect_pair(**args, evaluate=evaluate)
        self.assertEqual(
            report,
            dict(
                action="matched",
                combinations=27,
                contract=dict(wire=args["wire_pin"], rego=args["rego_pin"], goals=list(GOALS)),
            ),
        )
        self.assertEqual(evaluate.call_count, 27)
        self.assertEqual(len({canonical(call.args[1]) for call in evaluate.call_args_list}), 27)

    def test_both_split_directions_produce_only_a_counterexample_and_counts(self):
        for wire, rego in (("v1", "v2"), ("v2", "v1")):
            first = dict(
                facts=dict(current="yes", continuous="yes", citation="no"),
                goal="review.required",
                wire="supported" if wire == "v2" else "refuted",
                rego="supported" if rego == "v2" else "refuted",
            )
            self.assertEqual(
                inspect_pair(**self.pair(wire, rego), evaluate=fixture),
                dict(action="differ", combinations=27, mismatches=9, first=first),
            )

    def test_invalid_pins_bounds_and_missing_goals_stop_before_evaluation(self):
        base = self.pair()
        missing = base["wire"].replace(b"rerun.required", b"other.result")
        bad = [
            dict(wire_pin=None),
            dict(rego_pin=1),
            dict(wire_pin="a" * 64),
            dict(rego_pin="b" * 64),
        ]
        for key, values in (
            (
                "wire",
                (bytearray(base["wire"]), missing, b"x" * (MAX_POLICY + 1), base["wire"] + b" "),
            ),
            ("rego", (bytearray(base["rego"]), b"", b"x" * (MAX_REGO + 1))),
        ):
            for raw in values:
                bad.append({key: raw, key + "_pin": sha256(raw).hexdigest()})
        for change in bad:
            with self.subTest(fields=list(change)), self.assertRaises(WireError):
                inspect_pair(**(base | change), evaluate=self.fail)

    def test_count_by_input_and_preserve_original_facts(self):
        def disagree(raw, facts):
            answers = fixture(raw, facts)
            facts.clear()
            return {
                key: "supported" if value != "supported" else "refuted"
                for key, value in answers.items()
            }

        report = inspect_pair(**self.pair(), evaluate=disagree)
        self.assertEqual(report["mismatches"], 27)
        self.assertEqual(report["first"]["goal"], GOALS[0])
        self.assertEqual(
            report["first"]["facts"], dict(current="yes", continuous="yes", citation="yes")
        )

    def test_malformed_last_row_invalidates_earlier_disagreements(self):
        answers = dict.fromkeys(GOALS, "conflict")
        for bad in (None, {}, dict(answers, extra="unknown"), {**answers, GOALS[0]: True}):
            evaluate = Mock(side_effect=[answers] * 26 + [bad])
            with self.subTest(bad=bad), self.assertRaises(WireError):
                inspect_pair(**self.pair(), evaluate=evaluate)
            self.assertEqual(evaluate.call_count, 27)

    def test_cli_sends_only_a_complete_report_or_generic_error(self):
        common = [
            "opa",
            "--wire",
            "examples/policies/release_v1.pw",
            "--wire-pin",
            PINS["v1"]["wire"],
        ]
        for version, filename, code in (("v1", "release.rego", 0), ("v2", "release_v2.rego", 1)):
            argv = common + [
                "--rego",
                "integrations/opa/" + filename,
                "--rego-pin",
                PINS[version]["rego"],
            ]
            out, err = StringIO(), StringIO()
            with (
                redirect_stdout(out),
                redirect_stderr(err),
                patch("integrations.opa.preflight.LocalOPA", return_value=fixture),
            ):
                self.assertEqual(main(argv), code)
            result = inspect_pair(**self.pair(rego=version), evaluate=fixture)
            self.assertEqual(out.getvalue(), canonical(result) + "\n")
            self.assertEqual(err.getvalue(), "")
        for bad in (
            argv[:-1] + ["private"],
            argv + ["--rego-pin", "private"],
            argv + ["--private"],
        ):
            out, err = StringIO(), StringIO()
            with (
                redirect_stdout(out),
                redirect_stderr(err),
                patch("integrations.opa.preflight.LocalOPA", return_value=self.fail),
            ):
                self.assertEqual(main(bad), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(err.getvalue(), "release policy preflight failed\n")
