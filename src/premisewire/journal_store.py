"""Atomic reviewer-side persistence, separate from a publishing replica."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .journal import Journal, _rows
from .model import Policy, WireError
from .protocol import MAX_EVENTS, MAX_PACKET


class JournalStore:
    """Keep one receiver's checked history in SQLite across restarts and lost replies."""

    def __init__(self, path: str | Path, policy: Policy, receiver: str, *, read_only: bool = False):
        if str(path) in ("", ":memory:"):
            raise WireError("journal stores require a persistent filename")
        self.path = Path(path)
        self._empty = Journal(policy, receiver)
        self._read_only = read_only
        if read_only:
            return
        with self._transaction(write=True, create=True) as db:
            # Initialize only a new database. Never recreate a missing header
            # or adopt a replica or another application's existing database.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                self._metadata(db)
                return
            db.execute("""CREATE TABLE pw_journal (
                id INTEGER PRIMARY KEY CHECK(id=1), root TEXT NOT NULL,
                tip TEXT NOT NULL, groups INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE pw_publications (
                ordinal INTEGER PRIMARY KEY, payload BLOB NOT NULL)""")
            root = self._empty.pin
            db.execute("INSERT INTO pw_journal VALUES(1,?,?,0)", (root, root))

    @contextmanager
    def _transaction(self, *, write=False, create=False):
        if write and self._read_only:
            raise WireError("read-only journal")
        # Even a SELECT may first have to roll back a crashed writer. Only
        # explicitly read-only consumers give up this recovery capability.
        mode = "ro" if self._read_only else "rwc" if create else "rw"
        uri = self.path.resolve().as_uri() + "?mode=" + mode
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_PACKET)
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except sqlite3.Error as exc:
            raise WireError(f"journal database error: {exc}") from exc

    def _metadata(self, db):
        row = db.execute("SELECT root,tip,groups FROM pw_journal WHERE id=1").fetchone()
        if not row or row[0] != self._empty.pin:
            raise WireError("journal belongs to a different policy or receiver")
        return row[1], row[2]

    def _read(self, db):
        tip, count = self._metadata(db)
        if type(count) is not int or not 0 <= count <= MAX_EVENTS:
            raise WireError("invalid saved journal size")
        data = bytearray(self._empty.update())
        offsets = []
        for i, chunk in db.execute("SELECT ordinal,payload FROM pw_publications ORDER BY ordinal"):
            if (
                i != len(offsets) + 1
                or i > count
                or not isinstance(chunk, bytes)
                or not chunk
                or len(data) + len(chunk) > MAX_PACKET
            ):
                raise WireError("invalid or missing journal range")
            offsets.append(len(chunk))
            data.extend(chunk)
        if len(offsets) != count:
            raise WireError("missing publication in saved journal")
        journal = self._empty.apply(bytes(data), target=tip)
        if offsets != [len(group) for group in _rows(journal._log.policy, journal._steps)]:
            raise WireError("invalid saved journal boundaries")
        return journal

    def read(self) -> Journal:
        """Return a consistent checked copy, including any unobserved ranges."""
        with self._transaction() as db:
            return self._read(db)

    def apply(self, data: bytes, *, target: str, cache=None) -> Journal:
        """Serialize competing writers, storing only complete new groups."""
        with self._transaction(write=True) as db:
            prior = self._read(db)
            new = prior.apply(data, target=target, cache=cache)
            if new is not prior:
                start = len(prior._steps)
                chunks = _rows(new._log.policy, new._steps[start:])
                inserted = db.executemany(
                    "INSERT INTO pw_publications VALUES(?,?)", enumerate(chunks, start + 1)
                )
                updated = db.execute(
                    "UPDATE pw_journal SET tip=?,groups=? WHERE id=1", (new.pin, len(new._steps))
                )
                if inserted.rowcount != len(new._steps) - start or updated.rowcount != 1:
                    raise WireError("incomplete journal write")
        return new
