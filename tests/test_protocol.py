import itertools
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    Replica,
    WireError,
    canonical,
    cursor,
    digest,
    evaluate,
    load_packet,
    make_event,
    packet,
    parse,
    policy_id,
    receipt,
    render,
    verify,
)
from premisewire.protocol import decode
from premisewire.studio import sample


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        self.p, self.events = parse(sample("release"))
        self.goal = "release.ready"

    def test_golden(self):
        self.assertEqual(
            digest(self.p, self.events),
            "9df267b1ae8e7ebfff28e2b01b2430a80acaeee6361f6fc1bb69176953412ecd",
        )
        for name in ("release", "returns"):
            p, e = parse(sample(name))
            self.assertEqual(parse(render(p, e)), (p, e))
            restored = load_packet(p, (), canonical(packet(p, e)).encode())
            self.assertEqual(packet(p, e), packet(p, restored))
        self.assertEqual(
            parse('# a\nwire 1 abc\nsource ci x\nci:1 + x "सही"')[1][0].evidence, "सही"
        )

    def test_portable_inputs(self):
        e = make_event(self.p, (), "ci", "assert", "tests.pass", "Test complete \U0001fae8")
        self.assertEqual(load_packet(self.p, (), packet(self.p, [e]), writers="ci"), (e,))
        with self.assertRaises(WireError):
            load_packet(self.p, (), packet(self.p, [e]), writers=["typo"])
        with self.assertRaises(WireError):
            verify(self.p, [e], self.goal, receipt(self.p, [e], self.goal) | {"facts": {"bad": []}})

    def test_invalid_programs(self):
        for bad in (
            "",
            "wire 2 abc",
            "wire 1 abc",
            "wire 1 bad.\nsource a x",
            "source ci y",
            "source b x x",
            "rule ab y <- z",
            "rule ab x <- x",
            "rule a y <- x & !x",
            "rule a y <- !y",
            "rule a y <- x &",
            "rule a y <- x\nrule a z <- x",
            "rule a y <- z\nrule b z <- !y",
            'ci:2 + x "gap"',
            'ci:1 + !!x "sign"',
            "ci:1 + x 123",
            'ci:1 + x ""',
            'ci:1 + x "  "',
            'ci:1 + x "tab\\tend"',
            'ci:1 + x "a"\nsource b y',
            'ci:1 + x "ok"\nci:2 - ci:1 "no"\nci:3 - ci:1 "again"',
            'source qa x\nci:1 + x "ok"\nqa:1 - ci:1 "oops"',
            'ci:1 + x "' + "a" * 513 + '"',
            "source b " + " ".join(f"x{i}" for i in range(129)),
        ):
            with self.subTest(bad=bad[:50]), self.assertRaises(WireError):
                parse(
                    bad if not bad or bad.startswith("wire") else "wire 1 abc\nsource ci x\n" + bad
                )
        with self.assertRaises(WireError):
            make_event(self.p, (), "qa", "assert", "release.ready", "skip review")

    def test_no_ambiguous_json(self):
        for value in ['{"a":1,"a":2}', "NaN", "1.0", '"\\ud800"', "1e99", "[] []", b"\xff"]:
            with self.subTest(value=value), self.assertRaises(WireError):
                decode(value)

    def test_permutation_and_idempotence(self):
        p, events = self.p, self.events
        groups = [tuple(e for e in events if e.agent == name) for name in p.sources]
        for order in itertools.permutations(groups):
            local = ()
            for part in order:
                local = load_packet(p, local, packet(p, part))
                self.assertEqual(load_packet(p, local, packet(p, part)), local)
            self.assertEqual(evaluate(p, local, self.goal), evaluate(p, events, self.goal))
            self.assertEqual(digest(p, local), digest(p, events))

    def test_checkpoint_overlap_and_fork(self):
        p, e = self.p, self.events
        suffix = packet(p, e[:5], cursor(p, e[:4]))
        self.assertEqual(load_packet(p, e[:4], suffix, writers=["qa"]), e[:5])
        self.assertEqual(load_packet(p, e, suffix, writers=[]), e)
        for base in ((), e[:3], (make_event(p, (), "ci", "assert", "!tests.pass", "fork"),)):
            with self.assertRaises(WireError):
                load_packet(p, base, suffix)
        with self.assertRaisesRegex(WireError, "fork"):
            load_packet(p, base, packet(p, e))
        with self.assertRaisesRegex(WireError, "unexpected writer"):
            load_packet(p, e[:4], suffix, writers=["ci"])

    def test_corrupt_packet(self):
        p, e = self.p, self.events
        obj = packet(p, e)
        modified = [
            obj | {k: v}
            for k, v in [
                ("extra", True),
                ("events", None),
                ("events", []),
                ("base", {"ci": [True, "x"]}),
                ("policy", "a"),
                ("format", "wire"),
                ("digest", "wrong"),
            ]
        ]
        for k, v in [
            ("seq", True),
            ("prev", "a"),
            ("evidence", "altered"),
            ("agent", []),
            ("extra", "x"),
        ]:
            modified.append(obj | {"events": [obj["events"][0] | {k: v}, *obj["events"][1:]]})
        for obj in modified:
            with self.assertRaises(WireError):
                load_packet(p, (), obj)

    def test_policy_reordering(self):
        alt, _ = parse(
            sample("release").replace("tests.pass & review.clear", "review.clear & tests.pass")
        )
        self.assertEqual(policy_id(alt), policy_id(self.p))
        self.assertEqual(
            evaluate(alt, self.events, self.goal), evaluate(self.p, self.events, self.goal)
        )
        other, _ = parse(sample("release").replace("release.42", "release.43"))
        with self.assertRaises(WireError):
            load_packet(other, (), packet(self.p, self.events))

    def test_receipt_scope(self):
        p, e = parse(
            'wire 1 test\nsource a x y\nrule ok ready <- x\na:1 + x "good"\na:2 + y "other"\na:3 + x "also good"\na:4 - a:1 "wrong version"'
        )
        first = receipt(p, e[:1], "ready")
        self.assertTrue(verify(p, e[:2], "ready", first)["current"])
        delta = verify(p, e, "ready", first)
        self.assertFalse(delta["current"])
        self.assertEqual(delta["status"], "supported")
        self.assertEqual(delta["withdrawn"], ["a:1"])
        self.assertEqual(delta["added"], ["a:3"])
        with self.assertRaises(WireError):
            verify(p, e, "y", first)
        changed = make_event(p, (), "a", "assert", "x", "edited")
        self.assertEqual(verify(p, [changed], "ready", first)["replaced"], ["a:1"])

    def test_retraction_restores_original_active_facts(self):
        old = receipt(self.p, self.events[:3], self.goal)
        self.assertFalse(verify(self.p, self.events[:4], self.goal, old)["current"])
        self.assertTrue(verify(self.p, self.events[:5], self.goal, old)["current"])
        self.assertNotEqual(digest(self.p, self.events[:3]), digest(self.p, self.events[:5]))


class ReplicaTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "case.db"
        self.p, self.e = parse(sample("release"))
        self.db = Replica(self.path, self.p)

    def test_stale_and_atomic(self):
        p, e = self.p, self.e
        with self.assertRaises(WireError):
            self.db.receive(packet(p, e) | {"digest": "invalid"}, writers=p.sources)
        self.assertEqual(self.db.snapshot(), ())
        self.assertEqual(self.db.receive(packet(p, e[:3]), writers=p.sources), 3)
        with self.assertRaisesRegex(WireError, "stale"):
            self.db.record("qa", "assert", "!tests.pass", "failed", expected=digest(p, ()))
        before = self.db.snapshot()
        with self.assertRaises(WireError):
            self.db.receive(packet(p, e), writers=["qa"])
        self.assertEqual(self.db.snapshot(), before)
        self.assertEqual(self.db.receive(packet(p, e), writers=p.sources), 4)
        self.assertEqual(self.db.receive(packet(p, e), writers=[]), 0)
        self.assertEqual(digest(p, Replica(self.path, p).snapshot()), digest(p, e))
        with self.assertRaises(WireError):
            Replica(self.path, parse(sample("returns"))[0])

    def test_serialization(self):
        def record(i):
            return self.db.record("qa", "assert", "tests.pass", f"run {i}").seq

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sorted(pool.map(record, range(24))), list(range(1, 25)))
        self.assertEqual(len(self.db.snapshot()), 24)
