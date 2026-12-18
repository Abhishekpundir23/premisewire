"""Durable withdrawal obligations for offers issued by a local review authority.

The same SQLite commit that replaces a bound ticket or publishes a new
history queues a withdrawal. The host still owns authentication and retries.
"""

import sqlite3
from pathlib import Path

from .challenge import _pin
from .model import WireError
from .protocol import _hash
from .recheck import _name
from .review_desk import _pending_snapshot, _tickets
from .review_exchange import Message, ReviewExchange, _offer, withdraw_exchange_offer
from .tracked import TrackedTurnStore

_ERROR = "Review withdrawal unavailable."
_MAX_SEQUENCE = 2**53 - 1

# Keep the original agreement even after retirement. Only the names of
# watched notes are needed to identify which offers a correction affects.
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS review_issues (
        issue INTEGER PRIMARY KEY,
        sender TEXT NOT NULL,
        recipient TEXT NOT NULL,
        request TEXT NOT NULL,
        task TEXT NOT NULL,
        case_id TEXT NOT NULL,
        reviewer TEXT NOT NULL,
        offer TEXT NOT NULL UNIQUE,
        binding TEXT NOT NULL,
        UNIQUE(sender,recipient,request)
    )""",
    """CREATE TABLE IF NOT EXISTS review_watches (
        case_id TEXT NOT NULL,
        reviewer TEXT NOT NULL,
        note_id TEXT NOT NULL,
        issue INTEGER NOT NULL REFERENCES review_issues(issue),
        PRIMARY KEY(case_id,reviewer,note_id,issue)
    ) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS watches_by_issue ON review_watches(issue)",
    """CREATE TABLE IF NOT EXISTS review_outbox (
        sequence INTEGER PRIMARY KEY CHECK(sequence BETWEEN 1 AND 9007199254740991),
        sender TEXT NOT NULL,
        issue INTEGER NOT NULL UNIQUE REFERENCES review_issues(issue),
        acknowledged INTEGER NOT NULL DEFAULT 0 CHECK(acknowledged IN (0,1))
    )""",
    """CREATE INDEX IF NOT EXISTS review_outstanding ON review_outbox(sender,sequence)
       WHERE acknowledged=0""",
    # Allocate a sequence on retirement. An older offer that becomes
    # stale during a scan belongs after the current cursor.
    """CREATE TRIGGER IF NOT EXISTS withdraw_changed_display
       AFTER UPDATE OF ticket,confirmed ON review_displays
       WHEN OLD.ticket != NEW.ticket OR OLD.confirmed != NEW.confirmed
       BEGIN
         INSERT INTO review_outbox(issue,sender)
           SELECT w.issue,i.sender FROM review_watches w JOIN review_issues i ON i.issue=w.issue
           WHERE w.case_id=OLD.case_id AND w.reviewer=OLD.reviewer AND w.note_id=OLD.note_id
             AND NOT EXISTS (SELECT 1 FROM review_outbox o WHERE o.issue=w.issue)
           ORDER BY w.issue;
       END""",
    """CREATE TRIGGER IF NOT EXISTS withdraw_changed_publication
       AFTER UPDATE OF digest ON observer_streams
       WHEN OLD.digest != NEW.digest
       BEGIN
         INSERT INTO review_outbox(issue,sender)
           SELECT DISTINCT w.issue,i.sender FROM review_watches w JOIN review_issues i ON i.issue=w.issue
           WHERE w.case_id=OLD.case_id
             AND NOT EXISTS (SELECT 1 FROM review_outbox o WHERE o.issue=w.issue)
           ORDER BY w.issue;
       END""",
)
_SELECT = """SELECT i.*,o.sequence,o.acknowledged
             FROM review_outbox o JOIN review_issues i ON i.issue=o.issue
             WHERE o.sender=?"""


def _number(value: int, minimum: int, maximum: int = _MAX_SEQUENCE) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise WireError(f"expected an integer from {minimum} to {maximum}")
    return value


def _binding(exchange: ReviewExchange, request: str, identifier: str) -> str:
    return _hash(["premisewire/review-issue/1", exchange._scope, request, identifier])


def _initialized(db: sqlite3.Connection) -> bool:
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_outbox'"
        ).fetchone()
    )


def _prior(db: sqlite3.Connection, key: tuple[str, str, str]) -> sqlite3.Row | None:
    if not _initialized(db):
        return None
    row = db.execute(
        """SELECT i.*,o.sequence FROM review_issues i
           LEFT JOIN review_outbox o ON i.issue=o.issue
           WHERE i.sender=? AND i.recipient=? AND i.request=?""",
        key,
    ).fetchone()
    if row is not None and row["sequence"] is not None:
        raise WireError("cannot reissue a retired offer")
    return row


class ReviewOutbox:
    """One authenticated sender. Open the same v2 database as its ReviewDesk."""

    def __init__(self, database: str | Path, *, sender: str):
        self._store = TrackedTurnStore(database)
        self._sender = _name(sender)

    def issue(
        self,
        request: str,
        *,
        recipient: str,
        task: str,
        case_id: str,
        reviewer: str,
        encoding: str = "json",
        **inputs,
    ) -> dict:
        """Register the complete ticket set before returning the offer to the host."""
        exchange = ReviewExchange(
            self._store._path,
            sender=self._sender,
            recipient=recipient,
            task=task,
            case_id=case_id,
            reviewer=reviewer,
        )
        key = self._sender, recipient, _name(request)
        # A writer can recover the journal left by a crashed process. Reject
        # retired requests before the first read-only desk check opens files.
        with self._store._transaction() as db:
            _prior(db, key)
        current = exchange._snapshot(request, **inputs)
        identifier = current.source()
        message = _offer(identifier, encoding)
        binding = _binding(exchange, request, identifier)
        tickets = _tickets(current.pending)
        with self._store._transaction() as db:
            # Read files before acquiring the writer lock. A correction won
            # that race if these tickets no longer match the verified report.
            _pending_snapshot(db, case_id, current.expected, tickets)
            existing = _prior(db, key)
            if existing is not None:
                self._checked(existing)
                if existing["offer"] != identifier or existing["binding"] != binding:
                    raise WireError("expected an identical live review offer")
                return message
            for statement in _SCHEMA:
                db.execute(statement)
            issue = db.execute(
                """INSERT INTO review_issues
                   (sender,recipient,request,task,case_id,reviewer,offer,binding)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (*key, task, case_id, reviewer, identifier, binding),
            ).lastrowid
            db.executemany(
                "INSERT INTO review_watches(case_id,reviewer,note_id,issue) VALUES (?,?,?,?)",
                [(case_id, owner, note, issue) for owner, note in tickets],
            )
        return message

    def _checked(self, row: sqlite3.Row) -> tuple[ReviewExchange, dict]:
        exchange = ReviewExchange(
            self._store._path,
            sender=self._sender,
            recipient=row["recipient"],
            task=row["task"],
            case_id=row["case_id"],
            reviewer=row["reviewer"],
        )
        identifier = _pin(row["offer"])
        if row["sender"] != self._sender or row["binding"] != _binding(
            exchange, _name(row["request"]), identifier
        ):
            raise WireError(_ERROR)
        return exchange, _offer(identifier, "json")

    def pending(self, *, after: int = 0, limit: int = 100) -> list[dict]:
        """Page unacknowledged withdrawals. Restart each retry pass at zero."""
        _number(after, 0)
        _number(limit, 1, 100)

        def page(*, read_only: bool):
            with self._store._transaction(read_only=read_only) as db:
                if not _initialized(db):
                    return []
                return db.execute(
                    _SELECT + " AND o.acknowledged=0 AND o.sequence>? ORDER BY o.sequence LIMIT ?",
                    (self._sender, after, limit),
                ).fetchall()

        # Avoid taking a writer lock on every poll. Only a hot rollback
        # journal left by a process exit needs a writable opener.
        try:
            rows = page(read_only=True)
        except WireError as exc:
            if getattr(exc.__cause__, "sqlite_errorcode", None) != sqlite3.SQLITE_READONLY_ROLLBACK:
                raise
            rows = page(read_only=False)
        results = []
        for row in rows:
            _, offer = self._checked(row)
            results.append(
                dict(
                    sequence=row["sequence"],
                    sender=self._sender,
                    recipient=row["recipient"],
                    request=row["request"],
                    task=row["task"],
                    case_id=row["case_id"],
                    reviewer=row["reviewer"],
                    notice=withdraw_exchange_offer(offer),
                )
            )
        return results

    def acknowledge(self, sequence: int, acknowledgement: Message, *, recipient: str) -> bool:
        """Verify a reply from the authenticated recipient. False means already recorded."""
        _number(sequence, 1)
        _name(recipient)
        with self._store._transaction() as db:
            if not _initialized(db):
                raise WireError(_ERROR)
            row = db.execute(_SELECT + " AND o.sequence=?", (self._sender, sequence)).fetchone()
            if row is None or row["recipient"] != recipient:
                raise WireError(_ERROR)
            exchange, offer = self._checked(row)
            exchange.verify_withdrawal(row["request"], offer, acknowledgement)
            if row["acknowledged"]:
                return False
            db.execute("UPDATE review_outbox SET acknowledged=1 WHERE sequence=?", (sequence,))
            db.execute("DELETE FROM review_watches WHERE issue=?", (row["issue"],))
        return True
