"""Interchange vectors and end-to-end checks for the compact v1 encoding."""

import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from premisewire import (
    Replica,
    WireError,
    canonical,
    cursor,
    digest,
    load_packet,
    pack,
    packet,
    parse,
    render,
)
from premisewire.studio import sample


class BinaryTest(unittest.TestCase):
    def setUp(self):
        self.policy, self.events = parse(sample("release"))
        self.small, self.row = parse('wire 1 t\nsource a ok\na:1 + ok "OK"')
        self.vector = bytes.fromhex(
            "50574231"
            "b15d09efac8c666b709aaef756082dfee31e7211a0b72c1ba2d79c91622c947c"
            "3ebbcc9a5f616bb39002396f38fb788a7bf7bfe27bb76735669f00ba12c94bb8"
            "010000000001000000024f4b"
        )

    def test_reference_vector_and_all_cuts(self):
        self.assertEqual(pack(self.small, self.row), self.vector)
        self.assertEqual(load_packet(self.small, (), self.vector), self.row)
        for end in range(len(self.vector)):
            with self.subTest(end=end), self.assertRaises(WireError):
                load_packet(self.small, (), self.vector[:end])

    def test_empty_and_prefixes(self):
        for name in ("release", "returns"):
            p, e = parse(sample(name))
            for stop in range(len(e) + 1):
                for begin in range(stop + 1):
                    prefix = cursor(p, e[:begin])
                    frame = pack(p, e[:stop], prefix)
                    incoming = load_packet(p, e[:begin], frame, writers=p.sources)
                    self.assertEqual(
                        incoming, load_packet(p, e[:begin], canonical(packet(p, e[:stop], prefix)))
                    )
                    self.assertEqual(pack(p, incoming, prefix), frame)
                    self.assertEqual(load_packet(p, incoming, frame, writers=[]), incoming)
                    if begin:
                        with self.assertRaises(WireError):
                            load_packet(p, (), frame)

    def test_reject_noncanonical_fields(self):
        for pos, bad in (
            (3, b"2"),
            (4, b"\0"),
            (36, b"\0"),
            (68, b"\2"),
            (69, b"\1"),
            (72, b"\0\0"),
            (72, b"\x08\x01"),
            (74, b"\x01\0"),
            (74, b"\x80\x01"),
            (74, b"\0\x02"),
            (76, b"\0\0"),
            (76, b"\x08\x01"),
            (78, b"\xff"),
            (78, b"\0"),
            (80, b"\x10"),
        ):
            with self.subTest(pos=pos, bad=bad), self.assertRaises(WireError):
                load_packet(self.small, (), self.vector[:pos] + bad + self.vector[pos + len(bad) :])
        p, e = parse('wire 1 pair\nsource a ok\nsource b ok\na:1 + ok "OK"\nb:1 + ok "OK"')
        frame = pack(p, e)
        for groups in [frame[80:] + frame[69:80], frame[69:80] * 2]:
            with self.assertRaisesRegex(WireError, "out-of-order"):
                load_packet(p, (), frame[:69] + groups)

    def test_replica_atomicity_and_growing_histories(self):
        p, e = self.policy, self.events
        with tempfile.TemporaryDirectory() as root:
            db = Replica(Path(root) / "case.db", p)
            self.assertEqual(db.receive(pack(p, e[:3]), writers=p.sources), 3)
            checkpoint = cursor(p, db.snapshot())
            update = pack(p, e, checkpoint)
            before = db.snapshot()
            for bad, writers in [
                (update, ["qa"]),
                (update[:-1], p.sources),
                (update[:-1] + b"X", p.sources),
            ]:
                with self.assertRaises(WireError):
                    db.receive(bad, writers=writers)
                self.assertEqual(db.snapshot(), before)
            self.assertEqual(db.receive(update, writers=p.sources), 4)
            self.assertEqual(db.receive(update, writers=[]), 0)
            self.assertEqual(digest(p, db.snapshot()), digest(p, e))

    def test_seeded_cross_writer_permutations(self):
        rng = random.Random(317)
        lines = ["wire 1 case"] + [f"source {w} x y z" for w in "dcba"]
        live = {w: [] for w in "abcd"}
        seq = {w: 0 for w in live}
        for _ in range(144):
            w = rng.choice(list(live))
            seq[w] += 1
            eid = f"{w}:{seq[w]}"
            if live[w] and rng.random() < 0.35:
                target = live[w].pop(rng.randrange(len(live[w])))
                lines.append(f'{eid} - {target} "撤回"')
            else:
                lit = rng.choice(["x", "!y", "z", "!x"])
                live[w].append(eid)
                lines.append(f'{eid} + {lit} "✓ परीक्षण"')
        p, e = parse("\n".join(lines))
        first = pack(p, e)
        reordered = tuple(sorted(e, key=lambda event: event.agent, reverse=True))
        self.assertEqual(pack(p, reordered), first)
        self.assertEqual(set(load_packet(p, (), first)), set(e))
        for start in range(0, len(e), 17):
            frame = pack(p, e, cursor(p, e[:start]))
            self.assertEqual(digest(p, load_packet(p, e[:start], frame)), digest(p, e))

    def test_cli_roundtrip(self):
        def run(*args, input=None):
            proc = subprocess.run(
                [sys.executable, "-m", "premisewire", *args],
                input=input,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return proc.stdout

        with tempfile.TemporaryDirectory() as root:
            src, old, base = [Path(root) / name for name in ("new.pw", "old.pw", "base.json")]
            src.write_text(sample("release"))
            old.write_text(render(self.policy, self.events[:3]))
            base.write_bytes(run("cursor", old))
            message = run("send", src, "--binary", "--since", base)
            self.assertEqual(
                message, pack(self.policy, self.events, cursor(self.policy, self.events[:3]))
            )
            new = run("merge", old, "-", "--writer", "qa", "--writer", "reviewer", input=message)
            self.assertEqual(digest(*parse(new.decode())), digest(self.policy, self.events))
            self.assertIn(b'"status":"refuted"', run("impact", src, "release.ready", "--step", "4"))
