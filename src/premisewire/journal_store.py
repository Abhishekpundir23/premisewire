"""Atomic reviewer-side persistence, separate from a publishing replica."""

import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .journal import Journal, JournalCache, _check_pin, _rows
from .model import Policy, WireError
from .protocol import MAX_EVENTS, MAX_PACKET


@contextmanager
def _locked(db, *, write):
    try:
        with db:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_PACKET)
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield
    except sqlite3.Error as exc:
        raise WireError(f"journal database error: {exc}") from exc


def _identity(path):
    try:
        info = path.stat()
    except OSError as exc:
        raise WireError("journal file unavailable") from exc
    return info.st_dev, info.st_ino


def _version(db):
    # The counter only has meaning on this connection. Take it *inside*
    # the writer transaction so a later commit cannot hide a peer's write.
    row = db.execute("PRAGMA main.data_version").fetchone()
    return row[0] if row else None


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

    def _connect(self, *, create=False):
        # Even a SELECT may first have to roll back a crashed writer. Only
        # explicitly read-only consumers give up this recovery capability.
        mode = "ro" if self._read_only else "rwc" if create else "rw"
        uri = self.path.resolve().as_uri() + "?mode=" + mode
        try:
            return sqlite3.connect(uri, uri=True, timeout=10)
        except sqlite3.Error as exc:
            raise WireError(f"journal database error: {exc}") from exc

    @contextmanager
    def _transaction(self, *, write=False, create=False):
        if write and self._read_only:
            raise WireError("read-only journal")
        with closing(self._connect(create=create)) as db, _locked(db, write=write):
            yield db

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

    def apply(self, data: bytes, *, target: str, cache: JournalCache | None = None) -> Journal:
        """Serialize competing writers, storing only complete new groups."""
        return self._apply(lambda prior: prior.apply(data, target=target, cache=cache))

    def apply_partial(self, frame: bytes, *, local: Journal, suffix: bytes, target: str) -> Journal:
        """Check a partial delivery and persist complete publications in one transaction."""
        return self._apply(
            lambda prior: prior.apply_partial(frame, local=local, suffix=suffix, target=target)
        )

    def _apply(self, verify: Callable[[Journal], Journal]) -> Journal:
        with self._transaction(write=True) as db:
            prior = self._read(db)
            new = verify(prior)
            self._append(db, prior, new)
        return new

    def _append(self, db, prior, new):
        if new is prior:
            return
        start = len(prior._steps)
        count = len(new._steps) - start
        chunks = _rows(new._log.policy, new._steps[start:])
        before = db.total_changes
        inserted = db.executemany(
            "INSERT INTO pw_publications VALUES(?,?)", enumerate(chunks, start + 1)
        )
        updated = db.execute(
            "UPDATE pw_journal SET tip=?,groups=? WHERE id=1", (new.pin, len(new._steps))
        )
        if inserted.rowcount != count or updated.rowcount != 1:
            raise WireError("incomplete journal write")
        # A trigger could edit an old publication through this very connection.
        # Such edits do not change this connection's data_version.
        if db.total_changes - before != count + 1:
            raise WireError("unexpected additional journal writes")

    @contextmanager
    def session(self, *, target: str) -> Iterator["_Session"]:
        """Keep a checked journal and a private SQLite connection between updates.

        Open at an independently trusted pin. Use a dedicated, stable database
        file accessed only through SQLite. No transaction spans the caller's work.
        """
        if self._read_only:
            raise WireError("read-only journal")
        _check_pin(target)
        identity = _identity(self.path)
        with closing(self._connect()) as db:
            session = _Session(self, db, identity, target)
            try:
                yield session
            finally:
                session._closed = True


class _Session:
    """One writer's last acknowledged history. The connection stays on its opening thread."""

    def __init__(self, store, db, identity, target):
        self._store = store
        self._db = db
        self._identity = identity
        self._pid = os.getpid()
        self._closed = False
        with _locked(db, write=True):
            self._check_file()
            self._journal = store._read(db)
            if self._journal.pin != target:
                raise WireError("saved journal does not match the trusted opening pin")
            self._version = _version(db)

    def _check_file(self):
        if _identity(self._store.path) != self._identity:
            raise WireError("journal file was replaced")

    @property
    def journal(self) -> Journal:
        """The last acknowledged snapshot, without polling other writers."""
        return self._journal

    def apply(self, data: bytes, *, target: str, cache: JournalCache | None = None) -> Journal:
        """Verify against the retained history, then commit or confirm the same delivery."""
        return self._apply(lambda prior: prior.apply(data, target=target, cache=cache))

    def apply_partial(self, frame: bytes, *, local: Journal, suffix: bytes, target: str) -> Journal:
        """Commit or confirm a partial delivery using the original local snapshot."""
        return self._apply(
            lambda prior: prior.apply_partial(frame, local=local, suffix=suffix, target=target)
        )

    def _apply(self, verify: Callable[[Journal], Journal]) -> Journal:
        if self._closed or self._pid != os.getpid():
            raise WireError("journal session is closed or belongs to another process")
        prior = self._journal
        # Parsing and cache validation need no SQLite writer lock.
        new = verify(prior)
        db = self._db
        with _locked(db, write=True):
            self._check_file()
            version = _version(db)
            previous = self._version
            # Leave the cache invalid if a write, rollback or commit fails.
            self._version = None
            if (
                version is not None
                and version == previous
                and self._store._metadata(db) == (prior.pin, len(prior._steps))
            ):
                current = prior
            else:
                current = self._store._read(db)
            if current.pin == prior.pin:
                self._store._append(db, prior, new)
            elif current.pin != new.pin:
                raise WireError("saved journal changed since the session's last checked pin")
            # A peer may have committed the very update we verified above.
            # No other extension, regression or regrouping can be adopted here.
        self._journal = new
        self._version = version
        return new
