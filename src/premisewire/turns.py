"""A shared, local SQLite authority for single-use clarification turns."""

import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from .clarify import Clarification
from .model import WireError
from .protocol import NAME, canonical, decode
from .scope import GRANTS, _reader

_APPLICATION = 0x50575431  # PWT1
_ACTIVE = ("pending", "claimed")
_STOP = ("cancelled", "skipped", "unsupported")
_CLOSED = (*_STOP, "replaced", "revoked", "expired")
_SCHEMA = """CREATE TABLE turns (
    turn TEXT PRIMARY KEY NOT NULL,
    session TEXT NOT NULL,
    question TEXT NOT NULL,
    expires_at INTEGER NOT NULL CHECK(typeof(expires_at)='integer'
        AND expires_at BETWEEN 0 AND 9007199254740991),
    permission TEXT NOT NULL CHECK(permission IN ('status','receipt','both','none')),
    state TEXT NOT NULL CHECK(state IN (
        'pending','claimed','cancelled','skipped','unsupported','replaced','revoked',
        'expired','failed','answered','denied','clarify','mismatch','unavailable','superseded')),
    successor TEXT UNIQUE REFERENCES turns(turn),
    CHECK ((state='replaced') = (successor IS NOT NULL)),
    CHECK (turn <> successor)
)"""


def _now() -> int:
    return time.time_ns() // 1_000_000


def _millis(value: int) -> int:
    if type(value) is not int or not 0 <= value <= 2**53 - 1:
        raise WireError("expected nonnegative, safe integer Unix milliseconds")
    return value


def _id(value: str) -> str:
    if type(value) is not str or not NAME.fullmatch(value):
        raise WireError("expected a lowercase session or turn ID")
    return value


def _grant(grant: str) -> None:
    if type(grant) is not str or grant not in GRANTS:
        raise WireError("expected an explicit host grant")


def _lookup(db: sqlite3.Connection, session: str, turn: str) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM turns WHERE session=? AND turn=?", (_id(session), _id(turn))
    ).fetchone()
    if row is None:
        raise WireError("unknown clarification turn")
    return row


def _handle(row: sqlite3.Row) -> Clarification:
    q = decode(row["question"])
    if not isinstance(q, dict):
        raise WireError("invalid stored question")
    handle = Clarification(
        case_id=q.get("case"),
        baseline=q.get("baseline"),
        observed=q.get("observed"),
        turn=row["turn"],
        anchor=q.get("anchor"),
        mode=q.get("mode"),
    )
    if canonical(handle.question) != row["question"]:
        raise WireError("stored question does not match the turn")
    return handle


def _set(db: sqlite3.Connection, row: sqlite3.Row, state: str, *, successor: str | None = None):
    change = db.execute(
        "UPDATE turns SET state=?, successor=? WHERE turn=? AND session=? AND state=?",
        (state, successor, row["turn"], row["session"], row["state"]),
    )
    if change.rowcount != 1:
        raise WireError("clarification turn changed")
    return state


@dataclass(frozen=True)
class _Publication:
    bound: int
    current: int
    stop: str | None


class TurnStore:
    """Use one trusted file per authority. The host authenticates sessions and sets time.

    No transaction spans an evidence reader. Only the process that committed a claim
    may finish it. A crashed owner leaves a consumed turn, never a retryable lease.
    """

    _version = 1
    _extra_tables: tuple[str, ...] = ()

    def __init__(self, path: str | Path, *, clock: Callable[[], int] = _now):
        if not isinstance(path, str | Path) or str(path) in ("", ":memory:", "-"):
            raise WireError("expected a local turn database path")
        if not _reader(clock):
            raise WireError("expected a synchronous millisecond clock")
        self._path = Path(path).absolute()
        self._clock = clock

    @classmethod
    def create(cls, path: str | Path, *, clock: Callable[[], int] = _now) -> Self:
        """Exclusively initialize a new file. Opening an existing store never creates one."""
        store = cls(path, clock=clock)
        try:
            store._path.touch(mode=0o600, exist_ok=False)
        except OSError as exc:
            raise WireError("expected a new turn database file") from exc
        with store._transaction(create=True):
            pass
        return store

    @contextmanager
    def _transaction(self, *, create=False, read_only=False) -> Iterator[sqlite3.Connection]:
        try:
            mode = "ro" if read_only else "rw"
            connection = sqlite3.connect(self._path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
            with closing(connection) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
                if create:
                    db.execute(f"PRAGMA application_id={_APPLICATION}")
                    db.execute(f"PRAGMA user_version={self._version}")
                    db.execute(_SCHEMA)
                    for statement in self._extra_tables:
                        db.execute(statement)
                if (
                    db.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION
                    or db.execute("PRAGMA user_version").fetchone()[0] != self._version
                ):
                    raise WireError(f"expected a PremiseWire turn store v{self._version}")
                yield db
        except sqlite3.Error as exc:
            raise WireError(f"turn database: {exc}") from exc

    def _state(self, db: sqlite3.Connection, row: sqlite3.Row) -> str:
        if row["state"] in _ACTIVE and _millis(self._clock()) >= _millis(row["expires_at"]):
            return _set(db, row, "expired")
        return row["state"]

    def _bind(self, db: sqlite3.Connection, question: dict, revision: int | None) -> None:
        if revision is not None:
            raise WireError("a revision requires a tracked turn store")

    def _check(self, db: sqlite3.Connection, row: sqlite3.Row) -> _Publication | None:
        """V1 has no local observer. Tracked stores supply a revision check."""
        return None

    def issue(
        self,
        *,
        session: str,
        case_id: str,
        turn: str,
        anchor: str,
        mode: str,
        baseline: str,
        observed: str,
        grant: str,
        expires_at: int,
        replaces: str | None = None,
        revision: int | None = None,
    ) -> dict:
        """Commit before sending the question. Replacement closes the old turn atomically."""
        _id(session)
        _grant(grant)
        question = Clarification(
            case_id=case_id,
            baseline=baseline,
            observed=observed,
            turn=turn,
            anchor=anchor,
            mode=mode,
        ).question
        with self._transaction() as db:
            now = _millis(self._clock())
            old = _lookup(db, session, replaces) if replaces is not None else None
            if old is not None and old["state"] not in _ACTIVE:
                raise WireError("cannot replace a closed turn")
            if old is not None and now >= old["expires_at"]:
                # Commit this observation even when the replacement cannot proceed.
                _set(db, old, "expired")
            else:
                if _millis(expires_at) <= now:
                    raise WireError("a new turn must expire in the future")
                if old is not None and _handle(old).question["case"] != case_id:
                    raise WireError("replacement must belong to the same case")
                inserted = db.execute(
                    """INSERT INTO turns(turn, session, question, expires_at, permission, state)
                       VALUES (?,?,?,?,?,'pending') ON CONFLICT(turn) DO NOTHING""",
                    (turn, session, canonical(question), expires_at, grant),
                )
                if not inserted.rowcount:
                    raise WireError("turn ID already used")
                self._bind(db, question, revision)
                if old is not None:
                    _set(db, old, "replaced", successor=turn)
                return question
        raise WireError("cannot replace a closed turn")

    def status(self, *, session: str, turn: str) -> dict:
        """Inspect host metadata after a lost acknowledgement. Never replay an answer."""
        with self._transaction() as db:
            row = _lookup(db, session, turn)
            publication = self._check(db, row)
            record = dict(
                state=self._state(db, row),
                question=_handle(row).question,
                grant=row["permission"],
                expires_at=row["expires_at"],
                successor=row["successor"],
            )
            if publication:
                record.update(
                    revision=publication.bound,
                    published_revision=publication.current,
                    publication=publication.stop or "matched",
                )
            return record

    def close(self, *, session: str, turn: str, reason: str) -> str:
        """Stop a pending or in-flight turn. Return the state that actually won."""
        if type(reason) is not str or reason not in _STOP:
            raise WireError("expected cancelled, skipped or unsupported")
        with self._transaction() as db:
            row = _lookup(db, session, turn)
            state = self._state(db, row)
            return _set(db, row, reason) if state in _ACTIVE else state

    def restrict(self, *, session: str, turn: str, grant: str) -> str:
        """Narrow a pending grant. A reduction during work invalidates the whole claim."""
        _grant(grant)
        with self._transaction() as db:
            row = _lookup(db, session, turn)
            state = self._state(db, row)
            if state not in _ACTIVE or row["permission"] == grant:
                return state
            if grant != "none" and row["permission"] != "both":
                raise WireError("a restriction cannot add permissions")
            db.execute("UPDATE turns SET permission=? WHERE turn=?", (grant, turn))
            return _set(db, row, "revoked") if state == "claimed" else state

    def finish(
        self,
        wire: dict | str | bytes | None,
        *,
        session: str,
        turn: str,
        confirmed: str,
        load: Callable[[], tuple[dict, dict]] | None = None,
        latest: Callable[[], str | None] | None = None,
    ) -> dict:
        """Commit ownership before parsing. Publish the projection only after final commit."""
        with self._transaction() as db:
            row = _lookup(db, session, turn)
            if row["state"] != "pending":
                raise WireError("clarification turn already consumed")
            if self._state(db, row) == "expired":
                return dict(outcome="expired", answer=None)
            claim = self._check(db, row)
            if claim and claim.stop:
                return dict(outcome=_set(db, row, claim.stop), answer=None)
            _set(db, row, "claimed")

        try:
            result = _handle(row).finish(
                wire,
                state="active",
                confirmed=confirmed,
                grant=row["permission"],
                load=load,
                latest=latest,
            )
            with self._transaction() as db:
                owned = _lookup(db, session, turn)
                state = self._state(db, owned)
                if state in _CLOSED:
                    return dict(outcome=state, answer=None)
                if state != "claimed" or any(
                    owned[k] != row[k]
                    for k in ("permission", "expires_at", "question", "successor")
                ):
                    raise WireError("clarification claim changed")
                if claim and result["outcome"] == "answered":
                    # No intervening writer can change the publication between this
                    # check and the commit. External readers have already returned.
                    current = self._check(db, owned)
                    if not current or current.bound != claim.bound:
                        raise WireError("turn binding changed during the read")
                    if current.stop:
                        return dict(outcome=_set(db, owned, current.stop), answer=None)
                _set(db, owned, result["outcome"])
            return result
        except Exception:
            # A second failure recording the error must not obscure the first one.
            # The committed claim remains consumed even if this write fails.
            with suppress(WireError):
                with self._transaction() as db:
                    owned = _lookup(db, session, turn)
                    if owned["state"] == "claimed":
                        _set(db, owned, "failed")
            raise
