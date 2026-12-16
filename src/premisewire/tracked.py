"""Per-case evidence publications serialized with clarification decisions."""

import sqlite3

from .challenge import _pin
from .model import WireError
from .protocol import NAME
from .turns import TurnStore, _handle, _Publication

_HEADS = """CREATE TABLE heads (
    case_id TEXT PRIMARY KEY NOT NULL,
    revision INTEGER NOT NULL CHECK(typeof(revision)='integer'
        AND revision BETWEEN 1 AND 9007199254740991),
    fingerprint TEXT
)"""
_BINDINGS = """CREATE TABLE bindings (
    turn TEXT PRIMARY KEY NOT NULL REFERENCES turns(turn),
    case_id TEXT NOT NULL REFERENCES heads(case_id),
    revision INTEGER NOT NULL CHECK(typeof(revision)='integer'
        AND revision BETWEEN 1 AND 9007199254740991)
)"""


def _case(case_id: str) -> str:
    if type(case_id) is not str or not NAME.fullmatch(case_id):
        raise WireError("expected a lowercase case ID")
    return case_id


def _revision(value: int | None) -> int:
    if type(value) is not int or not 1 <= value <= 2**53 - 1:
        raise WireError("expected a positive safe integer revision")
    return value


def _head(db: sqlite3.Connection, case_id: str) -> dict:
    row = db.execute(
        "SELECT revision, fingerprint FROM heads WHERE case_id=?", (_case(case_id),)
    ).fetchone()
    if row is None:
        raise WireError("no published evidence for this case")
    rev, pin = row
    return dict(
        case=case_id, revision=_revision(rev), fingerprint=None if pin is None else _pin(pin)
    )


class TrackedTurnStore(TurnStore):
    """Local v2 authority. Only a trusted observer may advance a case's revision.

    The revision covers one case across all sessions in this file. Each publication
    is a complete observation. The authority cannot infer an unreported change.
    """

    _version = 2
    _extra_tables = (_HEADS, _BINDINGS)

    def publish(self, *, case_id: str, revision: int, fingerprint: str | None) -> dict:
        """Accept a newer snapshot or replay the current one. None marks an outage."""
        _case(case_id)
        _revision(revision)
        if fingerprint is not None:
            _pin(fingerprint)
        with self._transaction() as db:
            db.execute(
                """INSERT INTO heads(case_id, revision, fingerprint) VALUES (?,?,?)
                   ON CONFLICT(case_id) DO UPDATE SET
                    revision=excluded.revision, fingerprint=excluded.fingerprint
                   WHERE excluded.revision > heads.revision""",
                (case_id, revision, fingerprint),
            )
            head = _head(db, case_id)
            if head["revision"] != revision:
                raise WireError("stale evidence revision")
            if head["fingerprint"] != fingerprint:
                raise WireError("conflicting evidence at the same revision")
            return head

    def head(self, *, case_id: str) -> dict:
        """Return the latest publication known to this authority."""
        with self._transaction() as db:
            return _head(db, case_id)

    def _bind(self, db: sqlite3.Connection, question: dict, revision: int | None) -> None:
        expected = _revision(revision)
        head = _head(db, question["case"])
        if head["revision"] != expected or head["fingerprint"] != question["observed"]:
            raise WireError("question must match the published revision and fingerprint")
        db.execute(
            "INSERT INTO bindings(turn, case_id, revision) VALUES (?,?,?)",
            (question["turn"], question["case"], expected),
        )

    def _check(self, db: sqlite3.Connection, row: sqlite3.Row) -> _Publication:
        """Read the binding and current head in the caller's transaction."""
        question = _handle(row).question
        binding = db.execute(
            "SELECT case_id, revision FROM bindings WHERE turn=?", (row["turn"],)
        ).fetchone()
        if binding is None or binding["case_id"] != question["case"]:
            raise WireError("missing or invalid turn binding")
        revision = _revision(binding["revision"])
        head = _head(db, question["case"])
        if head["revision"] > revision:
            # Even a restored fingerprint cannot revive a superseded question.
            reason = "unavailable" if head["fingerprint"] is None else "superseded"
            return _Publication(revision, head["revision"], reason)
        if head["revision"] != revision or head["fingerprint"] != question["observed"]:
            raise WireError("inconsistent evidence revision or fingerprint")
        return _Publication(revision, revision, None)
