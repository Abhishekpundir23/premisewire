"""Partial transfer must preserve the reviewer's history, even on retry."""

import io
import json
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.journal_partial import estimate, inventory, receive, send
from experiments.journal_partial.compare import compare, main
from experiments.journal_partial.replay import SOURCE, archive, shipment, study
from experiments.journal_partial.timing import sweep
from premisewire import Journal, JournalStore, WireError, canonical, cursor, pack, parse

POLICY, OPENING, END = shipment("separate")
LOCAL = archive(POLICY, [e for e in END.events if e.agent == "dock"])


class PartialDelivery(unittest.TestCase):
    def test_only_the_unseen_billing_row_moves(self):
        request, minimum = estimate(OPENING, LOCAL)
        self.assertEqual(json.loads(request), cursor(POLICY, LOCAL.events))
        frame, packet = send(OPENING, END, request)
        self.assertEqual(frame, END.update(OPENING.pin, cached=True))
        self.assertEqual(packet, pack(POLICY, END.events, cursor(POLICY, END.events[:4])))
        self.assertNotIn(b"Bay 3", packet)
        self.assertIn(b"Second copy", packet)
        self.assertEqual(minimum, len(END.update(OPENING.pin)) - len(request + frame + packet))
        saved = receive(OPENING, LOCAL, frame, packet, END.pin)
        self.assertEqual(saved.update(), END.update())
        self.assertIs(receive(saved, LOCAL, frame, packet, END.pin), saved)

    def test_shorter_and_competing_writer_histories(self):
        shorter = archive(POLICY, [END.events[2]])
        self.assertEqual(inventory(END, shorter), b"{}")
        fork = archive(POLICY, [replace(END.events[2], evidence="Other dock")])
        with self.assertRaises(WireError):
            inventory(END, fork)
        with self.assertRaises(WireError):
            send(OPENING, END, inventory(OPENING, fork))
        frame, packet = send(OPENING, END, inventory(OPENING, LOCAL))
        for wrong in (shorter, fork, END, Journal(replace(POLICY, name="other"), "warehouse")):
            for now in (OPENING, END):
                with self.assertRaises(WireError):
                    receive(now, wrong, frame, packet, END.pin)

    def test_canonical_advances_only(self):
        req = inventory(OPENING, LOCAL)
        tip = json.loads(req)["dock"]
        same = canonical(cursor(POLICY, OPENING.events)).encode()
        malformed = [
            None,
            "{}",
            b"[]",
            b"\xff",
            b" " + req,
            req + b"\n",
            req[:-1] + b"," + req[1:],
            same,
            b" " * 8193,
            b'{"dock":null}',
            b'{"dock":[0]}',
            b'{"dock":[2.0,"a"]}',
            canonical({"dock": [3, tip[1]]}).encode(),
            canonical({"dock": [True, tip[1]]}).encode(),
            canonical({"absent": tip}).encode(),
        ]
        for bad in malformed:
            with self.subTest(bad=str(bad)[:35]), self.assertRaises(WireError):
                send(OPENING, END, bad)
        with self.assertRaises(WireError):
            send(LOCAL, END, req)

    def test_every_cut_and_single_byte_change_is_refused_on_first_delivery_and_retry(self):
        frame, packet = send(OPENING, END, inventory(OPENING, LOCAL))
        for now in (OPENING, END):
            before = now.update()
            for part, data in enumerate((frame, packet)):
                for i in range(len(data)):
                    for bad in (data[:i], data[:i] + bytes([data[i] ^ 1]) + data[i + 1 :]):
                        parts = [frame, packet]
                        parts[part] = bad
                        with self.assertRaises(WireError):
                            receive(now, LOCAL, *parts, END.pin)
            self.assertEqual(before, now.update())

    def test_exact_parts_and_receiver_are_required(self):
        request = inventory(OPENING, LOCAL)
        frame, suffix = send(OPENING, END, request)
        _, _, together = shipment("atomic")
        for now in (OPENING, END):
            for bad in (suffix + b"!", pack(POLICY, END.events), None, b"x" * (8 * 1024**2 + 1)):
                with self.assertRaises(WireError):
                    receive(now, LOCAL, frame, bad, END.pin)
            for bad in (LOCAL.pin, together.pin, "not-a-pin"):
                with self.assertRaises(WireError):
                    receive(now, LOCAL, frame, suffix, bad)
            with self.assertRaises(WireError):
                receive(now, LOCAL, together.update(OPENING.pin, cached=True), suffix, END.pin)
            with self.assertRaises(WireError):
                receive(now, LOCAL, END.update(OPENING.pin), b"", END.pin)
        later = Journal(POLICY, "ramp", END.events[:3], boundaries=END.boundaries[:3])
        with self.assertRaises(WireError):
            receive(later, LOCAL, frame, suffix, END.pin)

    def test_combined_cache_can_be_complete_without_a_complete_mirror(self):
        local = archive(POLICY, [e for e in END.events if e.agent != "freight"])
        frame, suffix = send(OPENING, END, inventory(OPENING, local))
        self.assertEqual(suffix, b"")
        redundant = pack(POLICY, END.events, cursor(POLICY, END.events))
        for now in (OPENING, END):
            self.assertEqual(receive(now, local, frame, suffix, END.pin).update(), END.update())
            with self.assertRaises(WireError):
                receive(now, local, frame, redundant, END.pin)
        empty, no_rows = send(END, END, b"{}")
        self.assertIs(receive(END, local, empty, no_rows, END.pin), END)

    def test_conservative_bound_counts_utf8_and_all_declared_writers(self):
        policy, events = parse(
            SOURCE.replace("Bay 3 occupied", "合" * 200).replace(
                "source dock blocked", "source dock blocked\nsource idle idle"
            )
        )
        before = Journal(policy, "ramp", events[:2], boundaries=OPENING.boundaries)
        end = Journal(policy, "ramp", events, boundaries=END.boundaries)
        local = archive(policy, events[2:4])
        request, minimum = estimate(before, local)
        self.assertGreater(minimum, 0)
        report = compare(before, end, local)
        self.assertEqual(report["inventory"], len(request))
        self.assertEqual(report["first"]["inline"] - report["first"]["partial"], minimum + 5)
        self.assertTrue(report["would_request"])

    def test_sender_selection_can_lose_bytes_after_paying_for_inventory(self):
        for width, expect in ((16, "skip"), (512, "partial")):
            result = sweep(32, width, "stale", rounds=2, warmups=0, exploratory=True)
            tx = result["transfers"]
            self.assertEqual(tx["estimate"]["route"], expect)
            self.assertLessEqual(tx["estimate"]["first"], tx["inline"]["first"])
        rows = sweep(32, 512, "fork", rounds=1, warmups=0, exploratory=True)["transfers"]
        self.assertEqual(rows["estimate"]["route"], "refused")
        self.assertGreater(rows["estimate"]["first"], rows["inline"]["first"])

    @unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
    def test_all_prefixes_and_three_publication_histories_in_both_languages(self):
        report = study()
        self.assertEqual(report["cases"], {"separate": 54, "atomic": 54, "gap": 54})
        self.assertEqual(report["with_suffix"], 99)
        self.assertEqual(report["exchanges"], 162)
        self.assertEqual(
            report["digest"], "526a394f3b7567eb95ca668d94a7e864f6dca674818980925284f1d353e98ce3"
        )


class CompareStores(unittest.TestCase):
    def test_read_only_replay_counts_bytes_and_checks_both_pins(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = root / "policy.pw"
            policy.write_text(SOURCE, encoding="utf-8")
            for j in (END, LOCAL):
                db = JournalStore(root / j.receiver, POLICY, j.receiver)
                db.apply(j.update(), target=j.pin)
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            args = [
                str(policy),
                "ramp",
                str(root / "ramp"),
                "--cache-store",
                "warehouse",
                str(root / "warehouse"),
                "--target",
                END.pin,
                "--cache-target",
                LOCAL.pin,
                "--since",
                OPENING.pin,
            ]
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(args), 0)
            self.assertEqual(json.loads(out.getvalue()), compare(OPENING, END, LOCAL))
            self.assertNotIn("Bay 3", out.getvalue())
            self.assertNotIn(END.pin, out.getvalue())
            for i in (2, 5, 7, 9, 11):
                bad = args.copy()
                bad[i] = str(root / "absent") if i in (2, 5) else "0" * 64
                out = io.StringIO()
                with redirect_stderr(io.StringIO()), redirect_stdout(out):
                    self.assertEqual(main(bad), 1)
                self.assertEqual(out.getvalue(), "")
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args + ["--target", END.pin])
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
