"""Reuse a checked source journal on one private, read-only SQLite connection."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from threading import current_thread

from .correction_edit import _journal
from .journal import Journal, _check_pin
from .model import WireError
from .protocol import NAME, policy_id
from .store import Replica

_ERROR = "Replica observation unavailable."


def _pin(value):
    if type(value) is not str:
        raise WireError(_ERROR)
    _check_pin(value)


class _Observer:
    def __init__(self, replica, receiver, db, path, identity):
        self._replica = replica
        self._receiver = receiver
        self._db = db
        self._path = path
        self._identity = identity
        self._policy = replica._pid
        self._owner = os.getpid(), current_thread()
        self._version = None
        self._journal: Journal | None = None
        self._busy = False

    def _stamp(self):
        # data_version is meaningful only on the same connection, outside
        # any retained read transaction. No application writes use this handle.
        if (
            self._db.in_transaction
            or self._replica.path.absolute() != self._path
            or not os.path.samestat(self._identity, self._path.stat())
            or self._replica._pid != self._policy
            or policy_id(self._replica.policy) != self._policy
        ):
            raise WireError(_ERROR)
        row = self._db.execute("PRAGMA main.data_version").fetchone()
        if row is None or type(row[0]) is not int:
            raise WireError(_ERROR)
        return row[0]

    def _snapshot(self, version):
        prior = self._journal
        if prior is not None and version == self._version:
            return prior
        with self._db:
            self._db.execute("BEGIN")
            checked = _journal(self._replica, self._db, self._receiver)
        if prior is not None:
            # Even a well-formed prefix, replacement or regrouping of
            # previously checked commits cannot replace the observed tip.
            checked._position(prior.pin)
        return checked

    def _read(self, request=None):
        if self._owner != (os.getpid(), current_thread()) or self._busy:
            raise WireError(_ERROR)
        self._busy = True
        try:
            version = self._stamp()
            checked = self._snapshot(version)
            if request is None:
                result = checked.pin
            else:
                saved, target = request
                _pin(saved)
                _pin(target)
                if checked.pin != target:
                    raise WireError(_ERROR)
                result = checked.update(saved)
            # Finish the read transaction before sampling again. In WAL
            # mode another publisher can commit during reconstruction.
            if self._stamp() == version:
                self._version, self._journal = version, checked
                return result
        except (OSError, sqlite3.Error, WireError, TypeError, ValueError, AttributeError):
            pass
        finally:
            self._busy = False
        raise WireError(_ERROR)

    def pin(self) -> str:
        """Read the latest checked source pin. This does not grant display access."""
        return self._read()

    def fetch(self, saved_pin: str, target_pin: str) -> bytes:
        """Supply one journal suffix only if the requested target is still current."""
        return self._read((saved_pin, target_pin))


@contextmanager
def observe_replica(replica: Replica, receiver: str, *, opening: str) -> Iterator[_Observer]:
    """Observe one source on the opening thread, starting at a trusted exact pin.

    Use a stable local file updated only through SQLite. The host separately
    authorizes journal access and every display. Reopen with a fresh anchor
    after a storage failure. No transaction spans the caller's work.
    """
    db = None
    reader = None
    try:
        try:
            if (
                type(replica) is not Replica
                or type(receiver) is not str
                or not NAME.fullmatch(receiver)
            ):
                raise WireError(_ERROR)
            _pin(opening)
            path = replica.path.absolute()
            identity = path.stat()
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)
            candidate = _Observer(replica, receiver, db, path, identity)
            if candidate.pin() == opening:
                reader = candidate
        except (OSError, sqlite3.Error, WireError, TypeError, ValueError, AttributeError):
            pass
        if reader is None:
            raise WireError(_ERROR)
        yield reader
    finally:
        if reader is not None:
            reader._owner = None
            reader._journal = None
        if db is not None:
            db.close()
