"""App-owned handles must preserve the requested fields and release no partial draft."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from experiments.restart import lookup
from premisewire import WireError, canonical
from premisewire.protocol import decode


class RestartLookup(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(self.root / "mira", "mira")
        self.path = self.root / "handles #.db"
        self.slots = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
        self.keys = lookup.issue(self.path, self.slots, **self.host)
        self.draft = canonical(self.keys).encode()

    def test_only_handles_cross_the_boundary_and_reopen_preserves_order_and_types(self):
        self.assertEqual(len(self.draft), 51)
        self.assertEqual(len(set(self.keys)), 2)
        for key in self.keys:
            self.assertRegex(key, r"^[A-Za-z0-9_-]{22}$")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                [d[0] for d in db.execute("SELECT * FROM handles").description],
                ["id", "epoch", "note", "field"],
            )
        before = self.path.read_bytes()
        result = lookup.resolve(self.path, self.draft + b"\n", self.slots, **self.host)
        self.assertEqual(result[0]["after"], "supported")
        self.assertIs(result[1]["after"], False)
        reverse = canonical(self.keys[::-1]).encode()
        self.assertEqual(
            lookup.resolve(self.path, reverse, self.slots[::-1], **self.host), result[::-1]
        )
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_map_missing_row_and_invalid_database(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM handles WHERE id=?", (self.keys[-1],))
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)
        self.path.write_bytes(b"invalid database contents")
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)
        self.path.unlink()
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)
        self.assertFalse(self.path.exists())

    def test_collision_rolls_back_the_whole_offer(self):
        keys = ["A" * 22, self.keys[0]]
        with (
            patch.object(lookup.secrets, "token_urlsafe", side_effect=keys),
            self.assertRaises(WireError),
        ):
            lookup.issue(self.path, self.slots, **self.host)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertCountEqual(
                list(db.execute("SELECT id FROM handles")), [(k,) for k in self.keys]
            )

    def test_noncanonical_invalid_or_misdirected_drafts(self):
        for draft in (
            None,
            self.keys,
            b"\xff",
            b"{}",
            b"[1,2]",
            b" " * 32769,
            b"[]",
            self.draft + b" ",
            self.draft + b"\n\n",
            canonical(self.keys[:1]).encode(),
            canonical(self.keys[:1] * 2).encode(),
            canonical(self.keys[::-1]).encode(),
        ):
            with self.subTest(draft=str(draft)[:25]), self.assertRaises(WireError):
                lookup.resolve(self.path, draft, self.slots, **self.host)
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, [{}, {}], **self.host)
        with self.assertRaises(WireError):
            lookup.issue(self.path, self.slots, **dict(self.host, pending=None))

    def test_unrequested_neighbor_changes_even_if_requested_answers_match(self):
        for key in ("pending", "packets"):
            path = self.host[key]
            path.write_text(canonical(decode(path.read_bytes())[:-1]))
        self.assertEqual(len(lookup.review_values(self.slots, **self.host)), 2)
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)

    def test_new_revocation_with_unchanged_ticket_file(self):
        _change("revoke", self.host, self.notes)
        with self.assertRaises(WireError):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)
        with self.assertRaises(WireError):
            lookup.issue(self.path, self.slots, **self.host)

    def test_ticket_file_replaced_during_evidence_check(self):
        read = lookup.review_values

        def changed(*args, **kwargs):
            values = read(*args, **kwargs)
            self.host["pending"].write_bytes(b"[]")
            return values

        with (
            patch.object(lookup, "review_values", side_effect=changed),
            self.assertRaises(WireError),
        ):
            lookup.resolve(self.path, self.draft, self.slots, **self.host)
