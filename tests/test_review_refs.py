"""A draft cannot choose the question, replace its queue or release a prefix."""

import json
import subprocess
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.cli import main
from premisewire.review_desk import ReviewDesk
from premisewire.review_refs import MAX_DRAFT, resolve_review_refs, review_refs, review_values


class References(unittest.TestCase):
    def desk(self, reviewer="mira"):
        return _write_case(Path(self.enterContext(TemporaryDirectory())), reviewer)

    def setUp(self):
        self.h, self.notes = self.desk()
        self.slots = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
        self.expected = [
            dict(id="brief", field="status", revision=3, after="supported", now="unverified"),
            dict(id="audit", field="receipt_current", revision=2, after=False, now="unverified"),
        ]
        self.refs = review_refs(self.slots, **self.h)
        self.wire = canonical(self.refs)

    def test_composition_preserves_the_hosts_order_and_typed_false(self):
        before = self.h["database"].read_bytes()
        self.assertEqual(len(self.wire), 99)
        for slot, token in zip(self.slots, self.refs, strict=True):
            self.assertRegex(token, r"^r1\.[A-Za-z0-9_-]{43}$")
            self.assertEqual(review_refs([slot], **self.h), [token])
        self.assertNotEqual(*self.refs)
        for payload in (self.wire, self.wire.encode() + b"\n"):
            actual = resolve_review_refs(payload, self.slots, **self.h)
            self.assertEqual(actual, self.expected)
            self.assertIs(actual[1]["after"], False)
        self.assertEqual(
            resolve_review_refs(canonical(self.refs[::-1]), self.slots[::-1], **self.h),
            self.expected[::-1],
        )
        self.assertEqual(review_values(self.slots, **self.h), self.expected)
        self.assertEqual(before, self.h["database"].read_bytes())

    def test_wrong_slot_order_extra_claim_and_alternate_encodings(self):
        for raw in (
            canonical(self.refs[::-1]),
            canonical(self.refs[:1]),
            canonical(self.refs + self.refs),
            canonical([self.refs[0]] * 2),
            canonical(self.expected),
            self.wire + " ",
            self.wire + "\r\n",
            self.wire + "\n\n",
            self.wire.replace("r1.", r"\u00721."),
            self.wire + (" " * MAX_DRAFT),
            b"\xff",
            "\ud800",
            None,
            self.refs,
        ):
            with self.subTest(raw=str(raw)[:20]), self.assertRaises(WireError):
                resolve_review_refs(raw, self.slots, **self.h)

    def test_invalid_or_unavailable_selection_withholds_all(self):
        for slots in (
            [],
            tuple(self.slots),
            [self.slots[0]] * 513,
            self.slots * 2,
            [dict(id="brief", field="status", after="refuted")],
            [dict(id="brief", field=False)],
            [dict(id="brief", field="receipt_current")],
            [dict(id="handoff", field="status")],
            [dict(id="unknown", field="status")],
            [dict(id="brief", field="status"), dict(id="audit", field="status")],
        ):
            with self.subTest(slots=str(slots)[:40]):
                for reader in (review_refs, review_values):
                    with self.assertRaises(WireError):
                        reader(slots, **self.h)
                with self.assertRaises(WireError):
                    resolve_review_refs(self.wire, slots, **self.h)

    def test_replacement_with_identical_visible_answers_still_changes_references(self):
        fresh, _ = self.desk()
        self.assertEqual(review_values(self.slots, **fresh), self.expected)
        self.assertTrue(set(self.refs).isdisjoint(review_refs(self.slots, **fresh)))
        with self.assertRaises(WireError):
            resolve_review_refs(self.wire, self.slots, **fresh)

    def test_changing_only_a_neighbor_invalidates_an_unchanged_selection(self):
        # Removing an unselected ticket leaves a valid smaller queue.
        for key in ("pending", "packets"):
            path = self.h[key]
            path.write_text(canonical(json.loads(path.read_bytes())[:-1]))
        self.assertEqual(review_values(self.slots, **self.h), self.expected)
        with self.assertRaises(WireError):
            resolve_review_refs(self.wire, self.slots, **self.h)

    def test_same_note_under_another_reviewer(self):
        jo, _ = self.desk("jo")
        brief = self.slots[:1]
        self.assertEqual(review_values(brief, **jo)[0]["after"], "refuted")
        with self.assertRaises(WireError):
            resolve_review_refs(canonical(self.refs[:1]), brief, **jo)
        with self.assertRaises(WireError):
            review_refs(self.slots, **(self.h | dict(reviewer="jo")))

    def test_pending_bytes_and_queue_integrity(self):
        path = self.h["pending"]
        records = json.loads(path.read_bytes())
        for bad in [json.dumps(records), canonical(records * 2), canonical(records[::-1]), "null"]:
            path.write_text(bad)
            with self.assertRaises(WireError):
                resolve_review_refs(self.wire, self.slots, **self.h)

    def test_changed_during_evidence_read_withholds_every_cell(self):
        from premisewire import review_tool

        read = review_tool._read

        def during(path, limit):
            data = read(path, limit)
            if path == self.h["feed"]:
                _change("confirm", self.h, self.notes)
            return data

        with patch.object(review_tool, "_read", side_effect=during), self.assertRaises(WireError):
            resolve_review_refs(self.wire, self.slots, **self.h)

    def test_maximum_queue_uses_one_history_read(self):
        from premisewire import review_tool

        slots = []
        notes = []
        for i in range(256):
            key = "item-" + str(i)
            notes.append(dict(self.notes[1], id=key, select="both", grant="both", confirmed="both"))
            slots.extend(dict(id=key, field=s["field"]) for s in self.slots)
        desk = ReviewDesk(self.h["database"])
        feed = self.h["feed"].read_bytes()
        pin = {k: self.h[k] for k in ("case_id", "expected")}
        rows = desk.prepare(feed, **pin, reviewer="mira", notes=notes)
        pending = [dict(id=r["id"], ticket=r["ticket"], reviewer="mira") for r in rows]
        packets = desk.explain_pending_reviews(feed, **pin, pending=pending)
        self.h["pending"].write_text(canonical(pending))
        self.h["packets"].write_text(canonical(packets))
        draft = canonical(review_refs(slots, **self.h))
        self.assertLess(len(draft), MAX_DRAFT)
        self.assertEqual(len(set(json.loads(draft))), 512)
        with patch.object(review_tool, "_read", wraps=review_tool._read) as read:
            result = resolve_review_refs(draft, slots, **self.h)
        self.assertEqual(len(result), 512)
        self.assertTrue(all(r["after"] is False for r in result[1::2]))
        self.assertEqual(sum(c.args[0] == self.h["feed"] for c in read.call_args_list), 1)

    def args(self, operation):
        self.selection = self.h["feed"].with_name("slots.json")
        self.selection.write_text(canonical(self.slots))
        args = ["observer", operation, str(self.h["feed"]), "--slots", str(self.selection)]
        for k in ("case_id", "expected", "reviewer", "database", "pending", "packets"):
            args.extend(["--case" if k == "case_id" else "--" + k, str(self.h[k])])
        return args

    def test_command_roundtrip_and_no_partial_stdout(self):
        def run(op, *extra, data=b"", code=0):
            proc = subprocess.run(
                [sys.executable, "-m", "premisewire", *self.args(op), *extra],
                capture_output=True,
                input=data,
                timeout=20,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            if code:
                self.assertFalse(proc.stdout)
                self.assertNotIn(b"Traceback", proc.stderr)
            else:
                self.assertFalse(proc.stderr)
            return proc.stdout

        wire = run("refs")
        self.assertEqual(wire, (self.wire + "\n").encode())
        values = run("values")
        self.assertEqual(json.loads(values), self.expected)
        self.assertEqual(run("resolve-refs", "--draft", "-", data=wire), values)
        run("resolve-refs", "--draft", "-", data=wire + b" ", code=2)
        run("resolve-refs", "--draft", "-", data=wire.ljust(MAX_DRAFT + 1), code=2)
        run("refs", "--slots", "-", code=2)
        _change("revoke", self.h, self.notes)
        run("resolve-refs", "--draft", "-", data=wire, code=2)

    def test_waiting_for_a_draft_cannot_repin_to_a_replacement(self):
        replacement, _ = self.desk()
        alternate = canonical(review_refs(self.slots, **replacement)).encode()
        args = self.args("resolve-refs") + ["--draft", "-"]

        def delayed(path, limit):
            if path != "-":
                return self.selection.read_bytes()
            self.assertEqual(limit, MAX_DRAFT)
            for key in ("database", "pending", "packets", "feed"):
                self.h[key].write_bytes(replacement[key].read_bytes())
            return alternate

        with (
            patch("premisewire.cli._read_bytes", side_effect=delayed),
            patch("sys.stdout") as out,
            patch("sys.stderr"),
        ):
            out.buffer = BytesIO()
            self.assertEqual(main(args), 2)
            self.assertEqual(out.buffer.getvalue(), b"")
        self.assertEqual(resolve_review_refs(alternate, self.slots, **self.h), self.expected)
