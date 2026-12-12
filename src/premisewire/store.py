"""Transactional local replicas. A file belongs to exactly one policy."""

import hashlib
import re
import secrets
import sqlite3
from collections.abc import Iterable
from contextlib import closing, contextmanager
from pathlib import Path

from .binary import MAGIC, _pack_log
from .model import Event, Policy, WireError
from .protocol import MAX_PACKET, _Log, canonical, decode, load_packet, policy_id

_DELIVERY = b"PWD1"
_ID_BYTES = 16
_PEER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")


def _check_peer(peer: str) -> None:
    if not isinstance(peer, str) or not _PEER.fullmatch(peer):
        raise WireError("invalid peer name")


def _prefix(log: _Log, raw: str) -> dict:
    checkpoint = decode(raw)
    log.check_prefix(checkpoint)
    return checkpoint


class Replica:
    """One SQLite database per session. Open a fresh connection for each transaction."""

    def __init__(self, path: str | Path, policy: Policy):
        if str(path) in ("", ":memory:"):
            raise WireError("replicas require a persistent filename")
        self.path = Path(path)
        self.policy = policy
        self._pid = policy_id(policy)
        with self._transaction(write=True) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS pw_session (id INTEGER PRIMARY KEY CHECK(id=1), policy TEXT NOT NULL)"
            )
            db.execute("INSERT OR IGNORE INTO pw_session VALUES (1, ?)", (self._pid,))
            db.execute("""CREATE TABLE IF NOT EXISTS pw_events (
                arrival INTEGER PRIMARY KEY, agent TEXT NOT NULL, seq INTEGER NOT NULL,
                kind TEXT NOT NULL, value TEXT NOT NULL, evidence TEXT NOT NULL, prev TEXT NOT NULL,
                UNIQUE(agent,seq))""")
            self._load(db)
            # Additive migration. Existing v1 replicas have no delivery state.
            db.execute("""CREATE TABLE IF NOT EXISTS pw_delivery (
                peer TEXT PRIMARY KEY NOT NULL,
                confirmed TEXT NOT NULL,
                pending TEXT,
                delivery_id BLOB,
                expected BLOB,
                CHECK ((pending IS NULL) = (expected IS NULL)),
                CHECK ((pending IS NULL) = (delivery_id IS NULL)),
                CHECK (length(delivery_id) = 16),
                CHECK (length(expected) = 32))""")

    @contextmanager
    def _transaction(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def _load(self, db) -> _Log:
        if (
            db.execute("SELECT policy FROM pw_session WHERE id=1").fetchone() != (self._pid,)
            or policy_id(self.policy) != self._pid
        ):
            raise WireError("replica policy mismatch")
        rows = db.execute(
            "SELECT agent,seq,kind,value,evidence,prev FROM pw_events ORDER BY arrival"
        )
        return _Log(self.policy, (Event(*row) for row in rows))

    @staticmethod
    def _save(db, new: Iterable[Event]):
        db.executemany(
            "INSERT INTO pw_events(agent,seq,kind,value,evidence,prev) VALUES(?,?,?,?,?,?)",
            ((e.agent, e.seq, e.kind, e.value, e.evidence, e.prev) for e in new),
        )

    def snapshot(self, *, require: dict | None = None) -> tuple[Event, ...]:
        """Return a consistent view containing at least the supplied writer prefixes.

        The caller must obtain this lower bound independently of the local
        replica. No checkpoint can rule out later, unannounced observations.
        """
        with self._transaction() as db:
            log = self._load(db)
            if require is not None:
                log.check_prefix(require)
            return tuple(log.by_id.values())

    def record(
        self, agent: str, kind: str, value: str, evidence: str, *, expected: str | None = None
    ) -> Event:
        """Append under an exclusive writer transaction, optionally checking the read version."""
        with self._transaction(write=True) as db:
            log = self._load(db)
            if expected is not None and expected != log.digest():
                raise WireError("stale snapshot, reread before recording")
            event = log.issue(agent, kind, value, evidence)
            self._save(db, (event,))
            return event

    def receive(self, data: str | bytes | dict, *, writers: Iterable[str]) -> int:
        """Merge an authenticated sender's packet. Return the number of new events."""
        if writers is None:
            raise WireError("explicit writer list required")
        with self._transaction(write=True) as db:
            local = self._load(db)
            merged = load_packet(self.policy, local.by_id.values(), data, writers=writers)
            new = merged[len(local.by_id) :]
            self._save(db, new)
            return len(new)

    def prepare(self, peer: str, *, full: bool = False) -> bytes | None:
        """Persist one pending sender checkpoint and return a PWD1 delivery.

        Retry from the last confirmed prefix. If new events have arrived, a
        newer offer supersedes the prior one and includes its unconfirmed rows.
        A full replay resets this peer's confirmed prefix and mints a fresh
        delivery ID. Use retry(peer) for that exact offer.
        """
        _check_peer(peer)
        if type(full) is not bool:
            raise WireError("full must be a boolean")
        with self._transaction(write=True) as db:
            log = self._load(db)
            row = db.execute(
                "SELECT confirmed, pending, delivery_id FROM pw_delivery WHERE peer=?", (peer,)
            ).fetchone()
            base = _prefix(log, row[0]) if row and not full else {}
            target = log.cursor()
            # Retries after a restart regenerate exactly the same bytes. Explicit
            # resyncs and different peers need distinct ACKs even if every event
            # and both cursors are identical.
            retry = not full and row is not None and row[1] == canonical(target)
            if base == target and not full and not retry:
                return None
            delivery_id = row[2] if retry else secrets.token_bytes(_ID_BYTES)
            data = _DELIVERY + delivery_id + _pack_log(log, base)
            if not retry:
                db.execute(
                    """INSERT INTO pw_delivery(peer, confirmed, pending, delivery_id, expected)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(peer) DO UPDATE SET confirmed=excluded.confirmed,
                         pending=excluded.pending, delivery_id=excluded.delivery_id,
                         expected=excluded.expected""",
                    (
                        peer,
                        canonical(base),
                        canonical(target),
                        delivery_id,
                        hashlib.sha256(data).digest(),
                    ),
                )
            return data

    def retry(self, peer: str) -> bytes | None:
        """Recover an in-flight delivery byte for byte, even after new appends.

        Use this on timeout when the producer is continuously writing. It
        prevents new events from displacing the offer being acknowledged.
        """
        _check_peer(peer)
        with self._transaction() as db:
            row = db.execute(
                """SELECT confirmed, pending, delivery_id, expected
                   FROM pw_delivery WHERE peer=? AND pending IS NOT NULL""",
                (peer,),
            ).fetchone()
            if row is None:
                return None
            log = self._load(db)
            target = _prefix(log, row[1])
            pending = _Log(
                self.policy,
                (
                    event
                    for event in log.by_id.values()
                    if event.agent in target and event.seq <= target[event.agent][0]
                ),
            )
            frame = _DELIVERY + row[2] + _pack_log(pending, _prefix(pending, row[0]))
            if hashlib.sha256(frame).digest() != row[3]:
                raise WireError("saved delivery does not match the local history")
            return frame

    def receive_ack(self, data: bytes, *, writers: Iterable[str]) -> bytes:
        """Merge bytes atomically. Acknowledge the exact frame only after commit.

        Sending the acknowledgment again is safe after a duplicate delivery.
        A host must bind both directions of this exchange to the intended peer.
        """
        offset = len(_DELIVERY) + _ID_BYTES
        if not (
            isinstance(data, bytes)
            and len(data) <= offset + MAX_PACKET
            and data.startswith(_DELIVERY)
            and data.startswith(MAGIC, offset)
        ):
            raise WireError("expected a PWD1 delivery containing a PWB1 frame")
        self.receive(data[offset:], writers=writers)
        return hashlib.sha256(data).digest()

    def confirm(self, peer: str, ack: bytes) -> bool:
        """Advance only to the latest offered checkpoint, never the current tip."""
        _check_peer(peer)
        if not isinstance(ack, bytes) or len(ack) != 32:
            raise WireError("expected a 32-byte acknowledgment")
        with self._transaction(write=True) as db:
            row = db.execute(
                "SELECT confirmed, pending FROM pw_delivery WHERE peer=? AND expected=?",
                (peer, ack),
            ).fetchone()
            if row is None:
                return False
            log = self._load(db)
            base, target = (_prefix(log, raw) for raw in row)
            if any(target.get(writer, [0])[0] < tip[0] for writer, tip in base.items()):
                raise WireError("pending checkpoint precedes confirmed history")
            db.execute(
                """UPDATE pw_delivery SET confirmed=pending, pending=NULL, delivery_id=NULL,
                       expected=NULL WHERE peer=?""",
                (peer,),
            )
            return True
