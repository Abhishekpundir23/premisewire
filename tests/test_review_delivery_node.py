"""A past receipt survives revocation. Opening the report still checks live access."""

import json
import os
import shutil
import sqlite3
import subprocess
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs, review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_SLOTS = [dict(id="audit", field="receipt_current"), dict(id="brief", field="status")]
_JS = """
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
import { DatabaseSync } from 'node:sqlite';
import { deliveryReceipt, readDelivery } from './integrations/node/review-delivery.mjs';
import { confirmDisplay } from './integrations/node/review-desk.mjs';

const denied = { message:'Review unavailable. Ask the host to refresh the review.' };
const rows = JSON.parse(fs.readFileSync(0, 'utf8'));
for (const {request, route, files, receipt, expected, replace, rejectDisplay} of rows) {
  const host = { ...route, ...files };
  const proof = () => deliveryReceipt(request, route);
  const read = () => readDelivery(request, host);
  if (receipt === null) assert.throws(proof, denied);
  else assert.deepEqual(proof(), receipt);
  if (rejectDisplay) {
    const { database, caseId, reviewer } = route;
    assert.throws(() => confirmDisplay(database, { caseId, reviewer, shown: [rejectDisplay] }));
  }

  if (replace) {
    // Same database and review tickets, but the replacement lacks the acceptance.
    const inode = fs.statSync(files.checkpoint).ino;
    const original = fs.readSync;
    let replaced = false;
    fs.readSync = function(fd, ...args) {
      if (!replaced && fs.fstatSync(fd).ino === inode) {
        replaced = true;
        fs.copyFileSync(replace, route.database);
      }
      return original(fd, ...args);
    };
    syncBuiltinESMExports();
    assert.throws(read, denied);
    assert.ok(replaced);
    assert.throws(proof, denied);
    continue;
  }
  if (expected === null) assert.throws(read, denied);
  else {
    // The last ticket check and the final arrival check must share a snapshot.
    const prepare = DatabaseSync.prototype.prepare;
    const snapshots = [];
    DatabaseSync.prototype.prepare = function(sql, ...args) {
      if (sql.includes('FROM review_displays') || sql.includes('FROM review_deliveries')) {
        snapshots.push([this, sql.includes('FROM review_displays'), this.isTransaction]);
      }
      return prepare.call(this, sql, ...args);
    };
    try {
      assert.deepEqual(read(), expected);
    } finally {
      DatabaseSync.prototype.prepare = prepare;
    }
    const tickets = snapshots.filter(([, desk]) => desk);
    const arrivals = snapshots.filter(([, desk]) => !desk);
    assert.ok(tickets.length >= 2 && arrivals.length >= 2);
    assert.equal(tickets.at(-1)[0], arrivals.at(-1)[0]);
    assert.ok(snapshots.every(([, , active]) => active !== false));
    assert.deepEqual(proof(), receipt);
    for (const key of ['slots','expected','digest','binding',Symbol('extra')]) {
      assert.throws(() => readDelivery(request, { ...host, [key]: 'supplied' }), denied);
    }
    assert.throws(() => deliveryReceipt(request, host), denied);
  }
}
"""


def _supported():
    return (
        os.name == "posix"
        and _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires POSIX and node:sqlite")
class ReviewDeliveryNode(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "desk #1 ? %"
        self.host, self.notes = _write_case(self.root, "mira")
        self.path = self.host["database"]
        self.store = ReviewDelivery(self.path, case_id="reviewtool", reviewer="mira")
        refs = review_refs(_SLOTS, **self.host)
        draft = self.root / "draft.json"
        self.pin = save_review_draft(draft, canonical(refs), refs)
        self.request = "report-7"
        self.job = dict(slots=_SLOTS, expected=self.host["expected"], digest=self.pin)
        self.store.enqueue(self.request, **self.job)
        self.route = dict(caseId="reviewtool", reviewer="mira", database=str(self.path))
        self.files = {k: str(self.host[k]) for k in ("pending", "feed", "packets")}
        self.files["checkpoint"] = str(draft)

    def row(self, receipt=None, expected=None, **changes):
        return (
            dict(
                request=self.request,
                route=self.route,
                files=self.files,
                receipt=receipt,
                expected=expected,
            )
            | changes
        )

    def check(self, rows):
        result = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", _JS],
            cwd=_ROOT,
            text=True,
            input=canonical(rows),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stdout or result.stderr)

    def test_exact_route_states_and_read_only_recovery(self):
        pending = self.root / "pending.db"
        shutil.copyfile(self.path, pending)
        self.store.enqueue("cancelled", **self.job)
        self.store.cancel("cancelled")
        receipt = self.store.deliver(self.request, **self.files)
        self.assertEqual(receipt, self.store.receipt(self.request))
        expected = self.store.read(self.request, **self.files)
        self.assertEqual(expected, review_values(_SLOTS, **self.host))
        self.assertIs(expected[0]["after"], False)
        missing = self.root / "absent.db"
        rows = [self.row(receipt, expected)]
        for route in (
            dict(reviewer="jo"),
            dict(caseId="other"),
            dict(database=str(missing)),
            dict(database=str(pending)),
            dict(database=":memory:"),
            dict(database="-"),
            dict(added=True),
            dict(reviewer=["mira"]),
        ):
            rows.append(self.row(route=self.route | route))
        for key in ("other", "cancelled", "report-7\n", ["report-7"], None):
            rows.append(self.row(request=key))
        original = self.path.read_bytes()
        self.check(rows)
        self.assertEqual(original, self.path.read_bytes())
        self.assertFalse(missing.exists())
        self.store.acknowledge(self.request, receipt)
        self.check([self.row(receipt, expected)])

    def test_history_survives_revocation_and_missing_source(self):
        receipt = self.store.deliver(self.request, **self.files)
        _change("revoke", self.host, self.notes)
        with self.assertRaises(WireError):
            self.store.read(self.request, **self.files)
        self.assertEqual(receipt, self.store.receipt(self.request))
        self.check([self.row(receipt)])
        self.store.acknowledge(self.request, receipt)
        self.host["feed"].unlink()
        Path(self.files["checkpoint"]).unlink()
        self.check([self.row(receipt)])

    def test_validate_binding_and_slot_schema_even_for_historical_receipts(self):
        self.store.deliver(self.request, **self.files)
        rows = []
        for i, slots in enumerate(
            (
                [],
                _SLOTS * 2,
                [dict(_SLOTS[0], extra=True)],
                [dict(_SLOTS[0], field="before")],
                [dict(_SLOTS[0], id="NOT_VALID")],
                [dict(id=f"item{n}", field="status") for n in range(257)],
                _SLOTS,
            )
        ):
            altered = self.root / f"bad-{i}.db"
            shutil.copyfile(self.path, altered)
            context = [
                "premisewire/review-delivery/1",
                self.request,
                "reviewtool",
                "mira",
                self.host["expected"],
                self.pin,
                slots,
            ]
            binding = sha256(canonical(context).encode()).hexdigest()
            text = json.dumps(slots, indent=2) if slots == _SLOTS else canonical(slots)
            with closing(sqlite3.connect(altered)) as db, db:
                db.execute("UPDATE review_deliveries SET slots=?,binding=?", (text, binding))
            rows.append(self.row(route=dict(self.route, database=str(altered))))
        for i, statement in enumerate(
            (
                "PRAGMA user_version=1",
                "PRAGMA application_id=0",
                "UPDATE review_deliveries SET slots=slots||char(0)",
                "UPDATE review_deliveries SET binding=binding||char(0)",
                "UPDATE review_deliveries SET digest='" + "0" * 64 + "'",
                "UPDATE review_deliveries SET binding='" + "0" * 64 + "'",
            )
        ):
            altered = self.root / f"changed-{i}.db"
            shutil.copyfile(self.path, altered)
            with closing(sqlite3.connect(altered)) as db, db:
                db.execute(statement)
            rows.append(self.row(route=dict(self.route, database=str(altered))))
        self.check(rows)

    def test_embedded_nul_on_desk_blocks_read_and_display_but_preserves_receipt(self):
        receipt = self.store.deliver(self.request, **self.files)
        pending = json.loads(self.host["pending"].read_bytes())
        brief = next(row for row in pending if row["id"] == "brief")
        shown = dict(id="brief", ticket=brief["ticket"])
        rows = []
        for table, column in (
            ("heads", "fingerprint"),
            ("observer_streams", "pins"),
            ("observer_streams", "digest"),
            ("review_displays", "note"),
            ("review_displays", "pending"),
            ("review_displays", "seen"),
        ):
            path = self.root / f"invalid-{column}.db"
            shutil.copyfile(self.path, path)
            where = "case_id='reviewtool'"
            if table == "review_displays":
                where += " AND reviewer='mira' AND note_id='brief'"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(f"UPDATE {table} SET {column}={column}||char(0)||'bad' WHERE {where}")
            desk = ReviewDelivery(path, case_id="reviewtool", reviewer="mira")
            self.assertEqual(desk.receipt(self.request), receipt)
            with self.assertRaises(WireError):
                desk.read(self.request, **self.files)
            rows.append(
                self.row(receipt, route=dict(self.route, database=str(path)), rejectDisplay=shown)
            )
        self.check(rows)

    def test_acceptance_disappears_during_checkpoint_read(self):
        pending = self.root / "pending.db"
        shutil.copyfile(self.path, pending)
        receipt = self.store.deliver(self.request, **self.files)
        self.check([self.row(receipt, replace=str(pending))])
