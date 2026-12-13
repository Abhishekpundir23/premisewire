"""Historical evidence of a local decision made by the publication authority."""

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .model import WireError
from .protocol import NAME, _hash, canonical, decode
from .reply import verify_reply

_AUTHORITY = 0x50574934  # PWI4
_ARCHIVE = 0x50574131  # PWA1, deliberately separate from a live inbox
_FORMAT = "premisewire/acceptance/1"
_ACK = "premisewire/acceptance-ack/1"
MAX_ACCEPTANCE = 2048


def _names(*values: str) -> None:
    if not all(isinstance(name, str) and NAME.fullmatch(name) for name in values):
        raise WireError("expected lowercase authority, destination and request identifiers")


def _acceptance(
    reply: dict, authority: str, destination: str, revision: int, snapshot: str
) -> dict:
    if type(revision) is not int or not 1 <= revision < 2**53:
        raise WireError("expected a positive safe integer acceptance revision")
    return {
        "format": _FORMAT,
        "id": _hash([_FORMAT, authority, destination, reply, revision, snapshot]),
        "authority": authority,
        "destination": destination,
        "revision": revision,
        "snapshot": snapshot,
        "reply": reply,
    }


def _accepted(context: dict, completion: dict | None) -> dict | None:
    if "authority" not in context:
        raise WireError("expected a request registered at the authority")
    if completion is None:
        return None
    return _acceptance(
        context["issued"],
        context["authority"],
        context["archive"],
        completion["revision"],
        completion["delivery"]["latest_snapshot"],
    )


def _archive_ack(record: dict) -> dict:
    return {
        "format": _ACK,
        "authority": record["authority"],
        "destination": record["destination"],
        "request": record["reply"]["request"],
        "id": record["id"],
    }


def _enable_authority(db: sqlite3.Connection, name: str) -> None:
    if db.execute("PRAGMA application_id").fetchone()[0] == _AUTHORITY:
        if db.execute("SELECT name FROM authority").fetchone() != (name,):
            raise WireError("this inbox is bound to another authority")
        return
    db.execute("CREATE TABLE authority (name TEXT NOT NULL)")
    db.execute("INSERT INTO authority VALUES (?)", (name,))
    db.execute("""CREATE TABLE archive_queue (
        request TEXT PRIMARY KEY NOT NULL REFERENCES requests(request),
        destination TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0
        CHECK (confirmed IN (0,1)))""")
    db.execute("CREATE INDEX unconfirmed ON archive_queue(request) WHERE confirmed=0")
    db.execute(f"PRAGMA application_id={_AUTHORITY}")


def _unconfirmed(db: sqlite3.Connection, after: str, limit: int) -> list[dict]:
    if db.execute("PRAGMA application_id").fetchone()[0] != _AUTHORITY:
        return []
    rows = db.execute(
        """SELECT request, name, destination FROM archive_queue CROSS JOIN authority
           WHERE confirmed=0 AND request > ? ORDER BY request LIMIT ?""",
        (after, limit),
    )
    return [{"request": key, "authority": name, "destination": dest} for key, name, dest in rows]


def _packet(wire: dict | str | bytes) -> dict:
    try:
        if isinstance(wire, dict):
            wire = canonical(wire)
        if not isinstance(wire, (str, bytes)) or len(wire) > MAX_ACCEPTANCE:
            raise WireError("expected up to 2048 bytes of acceptance JSON")
        raw = wire.encode() if isinstance(wire, str) else wire
        if len(raw) > MAX_ACCEPTANCE:
            raise WireError("oversize acceptance")
        record = decode(raw)
        encoded = canonical(record).encode()
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("reply"), dict)
            or raw not in (encoded, encoded + b"\n")
        ):
            raise WireError("expected canonical acceptance JSON")
        return record
    except WireError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise WireError("invalid acceptance JSON") from exc


def verify_acceptance(
    wire: dict | str | bytes,
    *,
    authority: str,
    destination: str,
    request: str,
    node: str,
    revision: int,
    before: str,
    reviewed: str,
    accepted: str,
    reviewed_unavailable: Iterable[str] = (),
    unavailable: Iterable[str] = (),
) -> dict:
    """Replay a historical decision using host-selected histories and revision.

    A current result here refers only to the specified acceptance checkpoint.
    The host must authenticate both the original service and its archive.
    """
    _, delivery = _verified(
        wire,
        authority=authority,
        destination=destination,
        request=request,
        node=node,
        revision=revision,
        before=before,
        reviewed=reviewed,
        accepted=accepted,
        reviewed_unavailable=reviewed_unavailable,
        unavailable=unavailable,
    )
    return delivery


def _verified(
    wire: dict | str | bytes,
    *,
    authority: str,
    destination: str,
    request: str,
    node: str,
    revision: int,
    before: str,
    reviewed: str,
    accepted: str,
    reviewed_unavailable: Iterable[str] = (),
    unavailable: Iterable[str] = (),
) -> tuple[dict, dict]:
    _names(authority, destination, request)
    record = _packet(wire)
    delivery = verify_reply(
        record["reply"],
        node,
        request=request,
        before=before,
        reviewed=reviewed,
        latest=accepted,
        reviewed_unavailable=reviewed_unavailable,
        unavailable=unavailable,
    )
    if not delivery["current"]:
        raise WireError("review was not current at acceptance")
    expected = _acceptance(
        record["reply"], authority, destination, revision, delivery["latest_snapshot"]
    )
    # Compare canonical forms, since Python equality equates true with revision 1.
    if canonical(record) != canonical(expected):
        raise WireError("acceptance differs from the trusted route, revision or history")
    return record, delivery


class AcceptanceLog:
    """An append-only historical archive. It never executes or reissues decisions."""

    def __init__(self, path: str | Path):
        if not isinstance(path, (str, Path)) or str(path) in ("", ":memory:", "-"):
            raise WireError("an acceptance log requires a persistent filename")
        self.path = Path(path).absolute()

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if write else "ro"
        try:
            connection = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True, timeout=10)
            with closing(connection) as db, db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                app = db.execute("PRAGMA application_id").fetchone()[0]
                if app != _ARCHIVE:
                    if (
                        app
                        or not write
                        or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                    ):
                        raise WireError("expected a PremiseWire acceptance log")
                    db.execute("""CREATE TABLE entries (
                        authority TEXT NOT NULL, request TEXT NOT NULL,
                        revision INTEGER NOT NULL, snapshot TEXT NOT NULL, record TEXT NOT NULL,
                        PRIMARY KEY(authority,request)) WITHOUT ROWID""")
                    db.execute("CREATE INDEX by_revision ON entries(authority,revision)")
                    db.execute(f"PRAGMA application_id={_ARCHIVE}")
                yield db
        except sqlite3.Error as exc:
            raise WireError(f"archive database: {exc}") from exc

    def record(
        self,
        wire: dict | str | bytes,
        *,
        authority: str,
        destination: str,
        request: str,
        node: str,
        revision: int,
        before: str,
        reviewed: str,
        accepted: str,
        reviewed_unavailable: Iterable[str] = (),
        unavailable: Iterable[str] = (),
    ) -> dict:
        """Persist one verified record per authority and request, even after lost replies."""
        # Freeze caller-owned dictionaries before verifying and saving the same bytes.
        record, _ = _verified(
            wire,
            authority=authority,
            destination=destination,
            request=request,
            node=node,
            revision=revision,
            before=before,
            reviewed=reviewed,
            accepted=accepted,
            reviewed_unavailable=reviewed_unavailable,
            unavailable=unavailable,
        )
        text = canonical(record)
        with self._transaction(write=True) as db:
            previous = db.execute(
                "SELECT record FROM entries WHERE authority=? AND request=?", (authority, request)
            ).fetchone()
            if previous is not None:
                if previous[0] != text:
                    raise WireError("conflicting acceptance for this authority and request")
                outcome = "duplicate"
            else:
                # Distinct requests at one publication revision must refer to one snapshot.
                same = db.execute(
                    "SELECT snapshot FROM entries WHERE authority=? AND revision=? LIMIT 1",
                    (authority, revision),
                ).fetchone()
                if same and same[0] != record["snapshot"]:
                    raise WireError("conflicting snapshot for this authority revision")
                db.execute(
                    "INSERT INTO entries VALUES (?,?,?,?,?)",
                    (authority, request, revision, record["snapshot"], text),
                )
                outcome = "archived"
        return {"outcome": outcome, "acceptance": record, "ack": _archive_ack(record)}

    def get(self, request: str, *, authority: str, destination: str) -> dict | None:
        """Read an earlier decision for this destination without reprocessing it."""
        _names(authority, destination, request)
        with self._transaction() as db:
            row = db.execute(
                "SELECT record FROM entries WHERE authority=? AND request=?", (authority, request)
            ).fetchone()
        if row is None:
            return None
        record = json.loads(row[0])
        if record["destination"] != destination:
            raise WireError("acceptance belongs to another destination")
        return record

    def ack(self, request: str, *, authority: str, destination: str) -> dict | None:
        """Recover a dropped acknowledgement from durable archive state."""
        record = self.get(request, authority=authority, destination=destination)
        return _archive_ack(record) if record is not None else None
