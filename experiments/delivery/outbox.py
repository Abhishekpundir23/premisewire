"""Conventional local outbox. Share the evidence check, implement delivery in plain SQL."""

import sqlite3
from contextlib import closing
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_checkpoint import resume_review_refs


class Outbox:
    """One trusted local store. Request IDs are unique for the lifetime of the study."""

    def __init__(self, database, *, case_id, reviewer):
        self.database = database
        self.route = (case_id, reviewer)

    def _connect(self):
        return sqlite3.connect(Path(self.database).as_uri() + "?mode=rw", uri=True)

    def enqueue(self, request, *, expected, digest, slots):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS app_queue (
                request TEXT PRIMARY KEY, case_id TEXT, reviewer TEXT, expected TEXT,
                digest TEXT, slots TEXT, acknowledged INTEGER DEFAULT 0)""")
            db.execute("CREATE TABLE IF NOT EXISTS app_recipient (request TEXT PRIMARY KEY)")
            db.execute(
                "INSERT INTO app_queue VALUES (?,?,?,?,?,?,0)",
                (request, *self.route, expected, digest, canonical(slots)),
            )

    def outbox(self):
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT request FROM app_queue WHERE case_id=? AND reviewer=? AND acknowledged=0",
                self.route,
            )
            return [dict(request=request) for (request,) in rows]

    def _lookup(self, db, request):
        record = db.execute(
            """SELECT expected,digest,slots,EXISTS(
                 SELECT 1 FROM app_recipient WHERE request=q.request)
               FROM app_queue q WHERE request=? AND case_id=? AND reviewer=?""",
            (request, *self.route),
        ).fetchone()
        if not record:
            raise WireError("missing application intent")
        return record

    def _resolve(self, record, files):
        expected, digest, slots, _ = record
        case_id, reviewer = self.route
        return resume_review_refs(
            files["checkpoint"],
            digest,
            decode(slots),
            case_id=case_id,
            reviewer=reviewer,
            database=self.database,
            expected=expected,
            feed=files["feed"],
            packets=files["packets"],
            pending=files["pending"],
        )

    def deliver(self, request, **files):
        # Serialize acceptance with publications. This simple control holds the
        # writer lock over a local file read, unlike the product.
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = self._lookup(db, request)
            if not record[-1]:
                self._resolve(record, files)
                db.execute("INSERT INTO app_recipient VALUES (?)", (request,))
            return request

    def acknowledge(self, request, receipt):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if request != receipt or not self._lookup(db, request)[-1]:
                raise WireError("unconfirmed application receipt")
            db.execute("UPDATE app_queue SET acknowledged=1 WHERE request=?", (request,))

    def read(self, request, **files):
        with closing(self._connect()) as db:
            record = self._lookup(db, request)
        if not record[-1]:
            raise WireError("no application arrival")
        return self._resolve(record, files)
