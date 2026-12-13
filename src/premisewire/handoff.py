"""Durable notification obligations and exact wire records for two local inboxes."""

import sqlite3

from .acceptance import _AUTHORITY
from .checkpoint import GUARDED_APPLICATION
from .model import WireError
from .protocol import NAME, _hash

HANDOFF_APPLICATION = 0x50574932  # PWI2
_NOTICE = "premisewire/notice/1"
_ACK = "premisewire/notice-ack/1"
_RETIRED = "premisewire/notice-retired/1"


def _route(notify: str | None, receive: str | None) -> dict:
    if notify is not None and receive is not None:
        raise WireError("a request can send or receive a notice, not both")
    for role, name in (("notify", notify), ("receive", receive)):
        if name is not None:
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise WireError(
                    "expected a lowercase destination identifier of up to 48 characters"
                )
            return {role: name}
    return {}


def _enable(db: sqlite3.Connection) -> None:
    # Opt in on the first routed registration. Older clients must refuse this
    # file rather than bypassing the receive check or forgetting to enqueue.
    if db.execute("PRAGMA application_id").fetchone()[0] not in (
        HANDOFF_APPLICATION,
        GUARDED_APPLICATION,
        _AUTHORITY,
    ):
        db.execute("""CREATE TABLE outbox (
            request TEXT PRIMARY KEY NOT NULL REFERENCES requests(request),
            destination TEXT NOT NULL,
            resolution TEXT CHECK(resolution IN ('acknowledged', 'retired')))""")
        db.execute("CREATE INDEX unresolved ON outbox(request) WHERE resolution IS NULL")
        db.execute(f"PRAGMA application_id={HANDOFF_APPLICATION}")


def _outstanding(db: sqlite3.Connection, after: str, limit: int) -> list[dict]:
    if db.execute("PRAGMA application_id").fetchone()[0] not in (
        HANDOFF_APPLICATION,
        GUARDED_APPLICATION,
        _AUTHORITY,
    ):
        return []
    rows = db.execute(
        """SELECT request, destination FROM outbox WHERE resolution IS NULL
           AND request > ? ORDER BY request LIMIT ?""",
        (after, limit),
    )
    return [{"request": key, "destination": name} for key, name in rows]


def _resolution(db: sqlite3.Connection, request: str) -> str | None:
    row = db.execute("SELECT resolution FROM outbox WHERE request=?", (request,)).fetchone()
    if row is None:
        raise WireError("missing outbox record")
    return row[0]


def _notice(context: dict, role: str) -> dict:
    """Derive from the host's independently validated request, never from incoming fields."""
    if role not in context:
        raise WireError(f"expected a request registered with {role}")
    issued = context["issued"]
    destination = context[role]
    # A stable ID across retries, independent of incidental checkpoint changes.
    # Include the entire original reply, including both snapshot fingerprints.
    return {
        "format": _NOTICE,
        "id": _hash([_NOTICE, destination, issued]),
        "destination": destination,
        "request": issued["request"],
        "node": issued["node"],
        "receipt": issued["reviewed_receipt"],
        "action": issued["action"],
    }


def _ack(notice: dict) -> dict:
    """A statement by the authenticated recipient about a past commit."""
    return {
        "format": _ACK,
        "id": notice["id"],
        "destination": notice["destination"],
        "request": notice["request"],
    }


def _retirement(notice: dict) -> dict:
    """A different statement. The recipient permanently closed an unrecorded ID."""
    return _ack(notice) | {"format": _RETIRED}
