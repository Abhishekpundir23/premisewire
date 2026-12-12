"""Transactional local replicas. A file belongs to exactly one policy."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing, contextmanager
from pathlib import Path

from .model import Event, Policy, WireError
from .protocol import _Log, load_packet, policy_id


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

    def snapshot(self) -> tuple[Event, ...]:
        with self._transaction() as db:
            return tuple(self._load(db).by_id.values())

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
