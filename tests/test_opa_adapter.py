"""Exercise CLI isolation and failure paths without installing OPA."""

import os
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from experiments.contracts.scenarios import fixture
from experiments.interval.corpus import cases
from integrations.opa.adapter import GOALS, LocalOPA
from integrations.opa.conformance import compare
from premisewire import WireError, canonical
from premisewire.review_contract import MAX_REGO, offer_contract, verify_contract

ROOT = Path(__file__).resolve().parents[1]
FACTS = dict(current="yes", continuous="no", citation="no")
ANSWERS = {
    "rerun.required": "refuted",
    "citation.reusable": "refuted",
    "release.approved": "conflict",
    "review.required": "supported",
}
OUTPUT = canonical([[ANSWERS]]).encode()


class Adapter(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fake = Path(folder.name) / "test opa"
        self.record = Path(folder.name) / "directory"

    def evaluator(self, code):
        self.fake.write_text(
            f"#!{sys.executable} -I\nimport os, sys, time\nfrom pathlib import Path\n"
            f"Path({str(self.record)!r}).write_text(str(Path.cwd()))\n" + code
        )
        self.fake.chmod(0o700)
        return LocalOPA(self.fake)

    def test_wire_to_rego_uses_only_approved_policy_and_three_facts(self):
        case = next(c for c in cases() if c.block == 1 and c.scenario == "recovered1")
        wire = (ROOT / "examples/policies/release_v2.pw").read_bytes()
        rego = (ROOT / "integrations/opa/release_v2.rego").read_bytes()
        pins = dict(wire=sha256(wire).hexdigest(), rego=sha256(rego).hexdigest())
        authority = dict(
            case=case.feed["case"],
            expected=case.feed["digest"],
            grant="both",
            opening=case.opening,
            reviewer="desk",
            epoch=1,
            contract=dict(**pins, goals=list(GOALS)),
        )
        evaluate = self.evaluator(f"""
assert 'OPA_TEST_MARKER' not in os.environ
assert sys.argv[1:] == ['eval', '--fail', '--strict', '--strict-builtin-errors',
    '--format=values', '--data', 'release.rego', '--stdin-input', 'data.release.decisions']
assert Path.cwd().stat().st_mode & 0o077 == 0
assert list(Path('.').iterdir()) == [Path('release.rego')]
assert Path('release.rego').read_bytes() == {rego!r}
assert sys.stdin.buffer.read() == {canonical([FACTS]).encode()!r}
sys.stdout.buffer.write({OUTPUT!r})
""")
        host = (lambda: authority, lambda: case.feed)
        sent = offer_contract(*host, {pins["wire"]: wire}.__getitem__)
        with patch.dict(os.environ, OPA_TEST_MARKER="private"):
            received = verify_contract(sent, *host, {pins["rego"]: rego}.__getitem__, rego=evaluate)
        self.assertEqual(received["answers"], [dict(goal=g, status=ANSWERS[g]) for g in GOALS])
        self.assertFalse(Path(self.record.read_text()).exists())

    def test_invalid_inputs_stop_before_launch(self):
        evaluate = self.evaluator("raise SystemExit(1)")
        for raw in (None, b"", "text", bytearray(b"a"), b"a" * (MAX_REGO + 1)):
            with self.assertRaises(WireError):
                evaluate(raw, FACTS)
        for data in (
            None,
            {},
            dict(FACTS, token="private"),
            dict(FACTS, current=True),
            dict(FACTS, citation="maybe"),
        ):
            with self.assertRaises(WireError):
                evaluate(b"module", data)
        self.assertFalse(self.record.exists())

    def test_one_typed_result_with_exact_keys_and_statuses(self):
        evaluate = self.evaluator("")
        replies = (
            None,
            ANSWERS,
            [ANSWERS],
            [[canonical(ANSWERS)]],
            [[ANSWERS, ANSWERS]],
            [[ANSWERS], [ANSWERS]],
            [[{}]],
            [[dict(ANSWERS, extra="refuted")]],
            *[[[{**ANSWERS, GOALS[0]: bad}]] for bad in ("maybe", True, [], None)],
        )
        duplicate = OUTPUT.replace(b"{", b'{"review.required":"refuted",')
        for raw in (
            b"",
            b"\xff",
            OUTPUT + OUTPUT,
            duplicate,
            *(canonical(x).encode() for x in replies),
        ):
            with (
                self.subTest(reply=raw),
                patch("integrations.opa.adapter._run", return_value=raw),
                self.assertRaises(WireError),
            ):
                evaluate(b"module", FACTS)

    def test_nonzero_exit_with_valid_stdout_aborts_and_cleans_up(self):
        evaluate = self.evaluator(f"""
sys.stdout.buffer.write({OUTPUT!r})
print('private failure detail',file=sys.stderr)
raise SystemExit(2)
""")
        with self.assertRaisesRegex(WireError, "^OPA evaluation failed$"):
            evaluate(b"module", FACTS)
        self.assertFalse(Path(self.record.read_text()).exists())

    def test_large_reply_with_correct_first_value_is_stopped(self):
        evaluate = self.evaluator(f"sys.stdout.buffer.write({OUTPUT!r} + b' '*100000)")
        with self.assertRaisesRegex(WireError, "too large"):
            evaluate(b"module", FACTS)
        self.assertFalse(Path(self.record.read_text()).exists())

    def test_timeout_does_not_release_partial_data(self):
        evaluate = self.evaluator(f"""
sys.stdout.buffer.write({OUTPUT!r})
sys.stdout.buffer.flush()
time.sleep(10)
""")
        with (
            patch("integrations.opa.adapter._TIMEOUT", 0.2),
            self.assertRaisesRegex(WireError, "timed out"),
        ):
            evaluate(b"module", FACTS)

    def test_executable_removed_after_setup(self):
        evaluate = self.evaluator("")
        self.fake.unlink()
        with self.assertRaisesRegex(WireError, "evaluation failed"):
            evaluate(b"module", FACTS)


class Conformance(unittest.TestCase):
    def test_synthetic_pairs_include_partial_split_agreement(self):
        evaluate = Mock(side_effect=fixture)
        result = compare(evaluate)["synthetic"]
        self.assertEqual(evaluate.call_count, 54)
        self.assertEqual((result["combinations"], result["goals"]), (27, 4))
        self.assertEqual(len(result["pairs"]), 4)
        for row in result["pairs"]:
            split = row["wire"] != row["rego"]
            self.assertEqual(
                (row["rows_equal"], row["rows_different"]), (18, 9) if split else (27, 0)
            )
            self.assertEqual(
                (row["statuses_equal"], row["statuses_different"]), (99, 9) if split else (108, 0)
            )

    def test_disagreement_with_the_application_is_fatal(self):
        with self.assertRaisesRegex(ValueError, "differs"):
            compare(lambda raw, facts: ANSWERS)
