"""Black-box checks of the cross-engine receipt and host trust boundary."""

import json
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from experiments.contracts.peers import exchange
from experiments.contracts.scenarios import PINS, files, fixture, plans
from integrations.opa.adapter import GOALS
from premisewire import WireError, canonical
from premisewire.review_contract import MAX_REGO, decide_contract, offer_contract, verify_contract

NODE = shutil.which("node")


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trial = next(plans())
        cls.store = files()

    def setUp(self):
        self.host = deepcopy(self.trial.live)
        self.args = (lambda: self.host, lambda: self.trial.after, self.store.__getitem__)

    def test_exact_stamp_and_only_one_policy_loaded(self):
        for engine, reader in (("wire", None), ("rego", fixture)):
            load = Mock(side_effect=self.store.__getitem__)
            host = Mock(return_value=self.host)
            stamp = offer_contract(host, self.args[1], load, rego=reader)
            self.assertEqual(host.call_count, 5)
            load.assert_called_once_with(self.host["contract"][engine])
            row = verify_contract(stamp, *self.args, rego=fixture if reader is None else None)
            payload = b"premisewire/review-contract/1\n" + canonical(row).encode() + b"\n"
            self.assertEqual(sha256(payload).digest(), stamp)
            self.assertEqual(row["opening"], self.host["opening"])
            self.assertEqual(row["contract"], self.host["contract"])
            self.assertEqual(
                row["answers"],
                [dict(goal=g, status=s) for g, s in zip(GOALS, self.trial.expected, strict=True)],
            )
            self.assertEqual(row, decide_contract(*self.args, rego=reader))

    def test_unchanged_goals_still_bind_both_pins_and_identity(self):
        for reader, other in ((None, "rego"), (fixture, "wire")):
            stamp = offer_contract(*self.args, rego=reader)
            pair = dict(self.host["contract"], **{other: "a" * 64})
            for change in (dict(epoch=2), dict(reviewer="peer"), dict(contract=pair)):
                live = dict(self.host, **change)
                with self.assertRaisesRegex(WireError, "contract delivery differs"):
                    verify_contract(stamp, lambda live=live: live, *self.args[1:], rego=reader)
            self.assertEqual(list(self.host["contract"]["goals"]), list(GOALS))

    def test_wrong_stamp_kind_order_and_size(self):
        stamp = offer_contract(*self.args)
        for wrong in (None, bytearray(stamp), stamp.hex(), stamp + b"\n", stamp[:-1], b"x" * 32):
            with self.assertRaisesRegex(WireError, "contract delivery differs"):
                verify_contract(wrong, *self.args, rego=fixture)
        self.host["contract"]["goals"].reverse()
        with self.assertRaisesRegex(WireError, "contract delivery differs"):
            verify_contract(stamp, *self.args, rego=fixture)
        self.assertEqual(offer_contract(*self.args), offer_contract(*self.args, rego=fixture))

    def test_withdrawal_at_every_boundary_suppresses_even_a_mismatch(self):
        for mode in ("decide", "offer", "verify"):
            for gate in range(1, 6):
                with self.subTest(mode=mode, gate=gate):
                    auth = Mock(side_effect=[self.host] * (gate - 1) + [{"grant": "receipt"}])
                    read = Mock(side_effect=self.args[1])
                    load = Mock(side_effect=self.args[2])
                    callback = Mock(side_effect=fixture)
                    args = (auth, read, load)
                    if mode == "offer":
                        self.assertIsNone(offer_contract(*args, rego=callback))
                    elif mode == "decide":
                        self.assertEqual(decide_contract(*args, rego=callback), {"action": "deny"})
                    else:
                        self.assertEqual(
                            verify_contract(b"expired", *args, rego=callback), {"action": "deny"}
                        )
                    self.assertEqual(auth.call_count, gate)
                    self.assertEqual(read.call_count, int(gate > 1))
                    self.assertEqual(load.call_count, int(gate > 2))
                    self.assertEqual(callback.call_count, int(gate > 3))

    def test_host_record_can_change_in_place_inside_the_adapter(self):
        for key in ("wire", "rego", "goals", "opening", "epoch"):
            self.host = deepcopy(self.trial.live)

            def callback(policy, facts, key=key):
                if key == "opening":
                    self.host["opening"]["fingerprint"] = "0" * 64
                elif key == "goals":
                    self.host["contract"]["goals"].reverse()
                elif key == "epoch":
                    self.host["epoch"] += 1
                else:
                    self.host["contract"][key] = "1" * 64
                return None

            self.assertEqual(decide_contract(*self.args, rego=callback), {"action": "deny"})

    def test_evaluator_only_gets_three_facts_and_approved_bytes(self):
        def callback(policy, facts):
            self.assertEqual(set(facts), {"current", "continuous", "citation"})
            self.assertEqual(policy, self.store[PINS["v1"]["rego"]])
            answer = fixture(policy, facts)
            facts.clear()
            return dict(reversed(list(answer.items())))

        row = decide_contract(*self.args, rego=callback)
        self.assertEqual(row, decide_contract(*self.args))
        row["opening"].clear()
        row["contract"]["goals"].clear()
        self.assertEqual(self.host, self.trial.live)

    def test_rejects_bad_results_including_extra_goals(self):
        ok = dict.fromkeys(GOALS, "supported")
        for result in (
            None,
            [],
            {},
            dict(ok, other="unknown"),
            dict(ok, **{GOALS[0]: None}),
            dict(ok, **{GOALS[0]: "yes"}),
        ):
            with self.assertRaises(WireError):
                offer_contract(*self.args, rego=Mock(return_value=result))
        with self.assertRaises(WireError):
            decide_contract(*self.args, rego=False)

    def test_invalid_pairs_before_reads(self):
        pair = self.host["contract"]
        bad = [
            None,
            {},
            dict(pair, extra=True),
            dict(pair, wire="0" * 63),
            dict(pair, rego=pair["rego"].upper()),
        ]
        bad.extend(
            dict(pair, goals=goals)
            for goals in (
                [],
                ["a", "a"],
                GOALS,
                ["!a"],
                ["a."],
                [True],
                ["a" * 65],
                [f"g{n}" for n in range(33)],
            )
        )
        for value in bad:
            self.host["contract"] = value
            with self.assertRaises(WireError):
                offer_contract(self.args[0], self.fail, self.fail)
        self.host["contract"] = pair
        self.host["unexpected"] = None
        with self.assertRaises(WireError):
            decide_contract(self.args[0], self.fail, self.fail)

    def test_bounded_pinned_policy_before_callback(self):
        callback = Mock()
        for raw in (b"", b"x" * (MAX_REGO + 1), b"modified", bytearray(b"abc")):
            if raw != b"modified":
                self.host["contract"]["rego"] = sha256(raw).hexdigest()
            with self.assertRaises(WireError):
                offer_contract(*self.args[:2], lambda raw_pin, raw=raw: raw, rego=callback)
        callback.assert_not_called()
        self.host["expected"] = "0" * 64
        with self.assertRaises(WireError):
            offer_contract(*self.args[:2], self.fail)

    def test_wire_requires_derived_goals_in_every_position(self):
        for i in (0, 3):
            for key in ("checks.pass", "other.unknown"):
                self.host = deepcopy(self.trial.live)
                self.host["contract"]["goals"][i] = key
                with self.assertRaises(WireError):
                    decide_contract(*self.args)

    def test_cli_wire_endpoint_and_denied_inputs(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            feed = path / "feed"
            feed.write_text(canonical(self.trial.after))
            auth = path / "auth"
            auth.write_text(canonical(self.host))
            pin = self.host["contract"]["wire"]
            (path / f"{pin}.pw").write_bytes(self.store[pin])

            def call(*args, code=0, stdin=b""):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "premisewire",
                        "observer",
                        "contract",
                        feed,
                        "--authority",
                        auth,
                        "--reviewer",
                        self.host["reviewer"],
                        "--case",
                        self.host["case"],
                        "--rules",
                        path,
                        *args,
                    ],
                    input=stdin,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(proc.returncode, code, proc.stderr)
                return proc.stdout

            stamp = call("--stamp")
            self.assertEqual(stamp, offer_contract(*self.args, rego=fixture))
            self.assertEqual(
                json.loads(call("--verify-stamp", "-", stdin=stamp)),
                decide_contract(*self.args, rego=fixture),
            )
            self.assertEqual(call("--verify-stamp", "-", stdin=stamp + b"x", code=2), b"")
            feed.unlink()
            auth.write_text('{"grant":"status"}')
            self.assertEqual(call("--stamp", code=1), b"")
            self.assertEqual(
                json.loads(call("--verify-stamp", path / "missing", code=1)), {"action": "deny"}
            )


@unittest.skipUnless(NODE, "requires Node")
class Interop(unittest.TestCase):
    def test_node_reader(self):
        subprocess.run(
            [NODE, "--test", "integrations/node/review-contract.test.mjs"],
            check=True,
            stdout=subprocess.PIPE,
            timeout=30,
        )

    def test_two_way_mixed_receipts(self):
        self.assertEqual(
            exchange(),
            dict(
                engine="fixture",
                checked_per_direction=144,
                rejected_per_direction=dict.fromkeys(
                    ("rerun", "late", "rule", "restored", "split"), 6
                ),
            ),
        )
