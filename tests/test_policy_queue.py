"""Queue freshness, atomic disclosure, single-rule parity and CLI behavior."""

import json
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from experiments.interval.corpus import cases
from experiments.policy_queue import study
from experiments.policy_queue.cost import full
from experiments.policy_queue.fixtures import direct, request
from premisewire import WireError, canonical
from premisewire import policy_queue as queue
from premisewire.policy_queue import decide_queue, offer_queue, verify_queue

NODE = shutil.which("node")
DENY = {"action": "deny"}


class Queue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = next(c for c in cases() if c.split == "test" and c.scenario == "recovered1")

    def setUp(self):
        self.host, self.files = request(self.case, 16, 4)
        self.args = (lambda: self.host, lambda: self.case.feed, self.files.__getitem__)

    def test_all_gates_withdraw_immediately_even_on_bad_delivery(self):
        for mode in ("send", "read", "bad"):
            for gate in range(1, 8):
                with self.subTest(mode=mode, gate=gate):
                    authority = Mock(side_effect=[self.host] * (gate - 1) + [{"grant": "none"}])
                    feed = Mock(return_value=self.case.feed)
                    files = Mock(side_effect=self.files.__getitem__)
                    args = authority, feed, files
                    if mode == "send":
                        self.assertIsNone(offer_queue(*args))
                    elif mode == "read":
                        self.assertEqual(decide_queue(*args), DENY)
                    else:
                        self.assertEqual(verify_queue(b"bad", *args), DENY)
                    self.assertEqual(authority.call_count, gate)
                    self.assertEqual(feed.call_count, int(gate > 1))
                    self.assertEqual(files.call_count, min(4, max(0, gate - 2)))

    def test_no_evidence_for_incomplete_grants(self):
        for grant in ("none", "receipt", "status"):
            self.host = {"grant": grant}
            args = (self.args[0], self.fail, self.fail)
            self.assertIsNone(offer_queue(*args))
            self.assertEqual(verify_queue(None, *args), DENY)
            self.assertEqual(decide_queue(*args), DENY)

    def test_mutable_authority_rechecked_including_nested_input_changes(self):
        original = deepcopy(self.host)
        for field in (
            "questions",
            "goal",
            "policy",
            "epoch",
            "case",
            "reviewer",
            "opening",
            "expected",
        ):
            with self.subTest(field=field):
                self.host = deepcopy(original)

                def replace(pin, field=field):
                    host = self.host
                    if field == "questions":
                        host[field].reverse()
                    elif field in {"policy", "goal"}:
                        host["questions"][-1][field] = "a" * 64
                    elif field == "epoch":
                        host[field] += 1
                    elif field == "opening":
                        host[field]["fingerprint"] = "0" * 64
                    elif field == "case":
                        host[field] = host["opening"]["case"] = "other"
                    else:
                        host[field] = "0" * 64 if field == "expected" else "another"
                    return self.files[pin]

                self.assertEqual(decide_queue(*self.args[:2], replace), DENY)

    def test_changed_approval_and_stale_or_malformed_stamp(self):
        stamp = offer_queue(*self.args)
        decision = decide_queue(*self.args)
        payload = b"premisewire/policy-queue/1\n" + canonical(decision).encode() + b"\n"
        self.assertEqual(stamp, sha256(payload).digest())
        for bad in (stamp[:-1], stamp + b"\n", bytearray(stamp), None, "bad", b"x" * 32):
            with self.assertRaisesRegex(WireError, "queue delivery differs"):
                verify_queue(bad, *self.args)
        for change in (
            dict(epoch=2),
            dict(reviewer="different"),
            dict(questions=self.host["questions"][::-1]),
            dict(questions=self.host["questions"][:-1]),
        ):
            updated = dict(self.host, **change)
            with self.assertRaisesRegex(WireError, "queue delivery differs"):
                verify_queue(stamp, lambda updated=updated: updated, *self.args[1:])
        self.assertEqual(verify_queue(stamp, *self.args), decision)

    def test_bounds_and_exact_schema_before_io(self):
        q = self.host["questions"][0]
        host = self.host
        opening = host["opening"]
        bad = [None, {}, dict(host, grant="yes"), dict(host, extra=None)]
        for key, values in {
            "expected": [None, "A" * 64, 0],
            "opening": [
                None,
                dict(opening, extra=1),
                dict(opening, case="other"),
                dict(opening, revision=True),
                dict(opening, digest="x"),
            ],
            "epoch": [0, -1, True, 2**53, 1.5],
            "reviewer": ["", "reviewer name", "x" * 49],
            "questions": [
                [],
                [q, q],
                [dict(q, foo=True)],
                tuple([q]),
                [{}],
                [None],
                [dict(q, goal=f"x{i}") for i in range(33)],
                [dict(q, policy=f"{i:064x}") for i in range(9)],
                [dict(q, policy="../other")],
                *[[dict(q, goal=goal)] for goal in ("!bad", True, "", None, "x" * 65, "foo.bar\n")],
            ],
        }.items():
            bad.extend(dict(host, **{key: value}) for value in values)
        for record in bad:
            with self.subTest(record=record), self.assertRaises(WireError):
                decide_queue(lambda record=record: record, self.fail, self.fail)

    def test_cached_policy_cannot_answer_an_input_or_undefined_atom(self):
        for goal in ("checks.pass", "interval.checked", "missing"):
            q = self.host["questions"][0]
            self.host["questions"] = [q, dict(q, goal=goal)]
            with self.assertRaises(WireError):
                offer_queue(*self.args)

    def test_a_bad_last_policy_or_stale_feed_aborts_delivery(self):
        last = list(self.files)[-1]
        with self.assertRaises(WireError):
            decide_queue(
                *self.args[:2], lambda pin: self.files[pin] + (b" " if pin == last else b"")
            )
        self.host["expected"] = "a" * 64
        with self.assertRaises(WireError):
            verify_queue(b"x" * 32, *self.args[:2], self.fail)

    def test_one_verification_per_history_and_one_solve_per_file_per_request(self):
        for n, p in ((1, 1), (16, 1), (32, 8)):
            self.host, files = request(self.case, n, p)
            files_read = Mock(side_effect=files.__getitem__)
            with (
                patch.object(queue, "review_interval", wraps=queue.review_interval) as check,
                patch.object(queue, "_propagate", wraps=queue._propagate) as solve,
            ):
                for k in (1, 2):
                    result = decide_queue(*self.args[:2], files_read)
                    self.assertEqual(check.call_count, k)
                    self.assertEqual(solve.call_count, p * k)
                    self.assertEqual(
                        [c.args[0] for c in files_read.call_args_list], list(files) * k
                    )
                    self.assertEqual(result, direct(self.case, self.host, files))
                    self.assertEqual(result, full(self.case, self.host, files))
                    if n > p:
                        self.assertIsNot(
                            result["answers"][0]["fired"], result["answers"][p]["fired"]
                        )

    def test_conflict_does_not_license_either_downstream_sign(self):
        raw = (
            b"wire 1 demo\nsource observer interval.checked checks.pass checks.steady citation.matches\n"
            b"rule a approve <- checks.pass\nrule b !approve <- !checks.steady\n"
            b"rule c ship <- approve\nrule d hold <- !approve\n"
        )
        pin = sha256(raw).hexdigest()
        self.host["questions"] = [
            dict(policy=pin, goal=goal) for goal in ("ship", "hold", "approve")
        ]
        result = decide_queue(*self.args[:2], lambda _: raw)
        self.assertEqual(result, full(self.case, self.host, {pin: raw}))
        self.assertEqual(
            [r["status"] for r in result["answers"]], ["unknown", "unknown", "conflict"]
        )

    def test_cli_revocation_while_opening_stamp_hides_mismatch(self):
        from contextlib import redirect_stdout
        from io import BytesIO, TextIOWrapper
        from types import SimpleNamespace

        from premisewire.observer_cli import run

        args = SimpleNamespace(
            operation="policy-queue",
            authority="authority",
            feed="history",
            case=self.host["case"],
            reviewer=self.host["reviewer"],
            rules="rules",
            stamp=False,
            verify_stamp="incoming",
        )
        reads = []

        def read(path, *limits, **opts):
            reads.append(path)
            if path == "authority":
                return canonical(self.host).encode()
            if path == "history":
                return canonical(self.case.feed).encode()
            if path == "incoming":
                self.host["grant"] = "none"
                return b"x" * 32
            return self.files[Path(path).stem]

        output = TextIOWrapper(BytesIO(), encoding="utf8")
        with redirect_stdout(output):
            self.assertEqual(run(args, read), 1)
        self.assertEqual(reads[-2:], ["incoming", "authority"])
        self.assertEqual(output.buffer.getvalue(), b'{"action":"deny"}\n')

    def test_cli_round_trip_stdin_wrong_reviewer_and_oversize_stamp(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            approval = path / "host.json"
            approval.write_text(canonical(self.host))
            for pin, raw in self.files.items():
                (path / f"{pin}.pw").write_bytes(raw)
            feed = path / "feed.json"
            feed.write_text(canonical(self.case.feed))

            def call(
                *extra,
                stdin=b"",
                reviewer=self.host["reviewer"],
                case=self.host["case"],
                src=feed,
                code=0,
            ):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "premisewire",
                        "observer",
                        "policy-queue",
                        src,
                        "--case",
                        case,
                        "--reviewer",
                        reviewer,
                        "--authority",
                        approval,
                        "--rules",
                        path,
                        *extra,
                    ],
                    input=stdin,
                    capture_output=True,
                    timeout=12,
                )
                self.assertEqual(proc.returncode, code, proc.stderr)
                return proc.stdout

            stamp = call("--stamp", src="-", stdin=feed.read_bytes())
            self.assertEqual(stamp, offer_queue(*self.args))
            self.assertEqual(
                json.loads(call("--verify-stamp", "-", stdin=stamp)), decide_queue(*self.args)
            )
            for bad in (stamp[:-1], stamp + b"x"):
                self.assertEqual(call("--verify-stamp", "-", stdin=bad, code=2), b"")
            self.assertEqual(call("--verify-stamp", "-", src="-", code=2), b"")
            feed.unlink()
            for changed in (dict(reviewer="different"), dict(case="other")):
                self.assertEqual(json.loads(call(code=1, **changed)), DENY)
            approval.write_text('{"grant":"none"}')
            self.assertEqual(call("--stamp", code=1), b"")
            self.assertEqual(json.loads(call("--verify-stamp", path / "missing", code=1)), DENY)
            approval.write_text('{"grant":"both","grant":"none"}')
            self.assertEqual(call(code=2), b"")


@unittest.skipUnless(NODE, "requires Node")
class Peers(unittest.TestCase):
    def test_node_reader(self):
        subprocess.run(
            [NODE, "--test", "integrations/node/policy-queue.test.mjs"],
            check=True,
            stdout=subprocess.PIPE,
            timeout=30,
        )

    def test_held_out_queues_both_directions(self):
        results = study()
        self.assertEqual(results["histories"], 72)
        self.assertEqual(results["counts"], dict(checked=288, deny=24, reject=24))
        self.assertEqual(
            sum(len(r["decision"]["answers"]) for r in results["rows"] if r["decision"]), 3816
        )
        self.assertTrue(
            all(r["decision"] is None for r in results["rows"] if r["outcome"] != "checked")
        )
