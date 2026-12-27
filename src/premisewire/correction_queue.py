"""Record one final correction choice per conversation in a trusted local SQLite file."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from .correction_choices import verify_correction_choice, verify_correction_choices
from .correction_expansion import expand_correction_choices, verify_expanded_choice
from .correction_submission import _conversation, read_correction_submission
from .correction_target import _Latest
from .journal import Journal
from .model import WireError
from .protocol import canonical

_APPLICATION = 0x50574351  # PWCQ
_MAX_SEQUENCE = 2**53 - 1
_ERROR = "correction queue unavailable"


def _path(path):
    if not isinstance(path, (str, Path)) or str(path) in ("", ":memory:"):
        raise WireError("expected a persistent correction queue path")
    try:
        return Path(path).absolute()
    except (OSError, ValueError):
        raise WireError(_ERROR) from None


@contextmanager
def _open(path, *, write):
    try:
        if not path.is_file():
            raise WireError(_ERROR)
        connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)
        with closing(connection) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    except (OSError, sqlite3.Error):
        raise WireError(_ERROR) from None


def _identity(db):
    if (
        db.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION
        or db.execute("PRAGMA user_version").fetchone()[0] != 1
    ):
        raise WireError(_ERROR)
    row = db.execute("SELECT identity FROM queue WHERE singleton=1").fetchone()
    if row is None or type(row[0]) is not str or len(row[0]) != 32:
        raise WireError(_ERROR)
    return row[0]


def _lookup(db, conversation):
    row = db.execute(
        """SELECT c.*, d.sequence, d.stage, d.selection
           FROM conversations c LEFT JOIN decisions d USING(conversation)
           WHERE c.conversation=?""",
        (conversation,),
    ).fetchone()
    if row is None:
        raise WireError("unknown correction conversation")
    return row


class CorrectionQueue:
    """One local review log. Only the host can authenticate its users and inputs."""

    @classmethod
    def create(cls, path: str | Path) -> "CorrectionQueue":
        """Create a new file exclusively. Never initialize over an existing queue."""
        path = _path(path)
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except (OSError, ValueError):
            raise WireError(_ERROR) from None
        with _open(path, write=True) as db:
            db.execute(f"PRAGMA application_id={_APPLICATION}")
            db.execute("PRAGMA user_version=1")
            db.execute("""CREATE TABLE queue (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity TEXT NOT NULL)""")
            db.execute("INSERT INTO queue VALUES(1,?)", (uuid4().hex,))
            db.execute("""CREATE TABLE conversations (
                conversation TEXT PRIMARY KEY NOT NULL,
                view TEXT NOT NULL CHECK(view IN ('short','all')),
                menu BLOB NOT NULL, more BLOB, display BLOB,
                CHECK ((more IS NULL AND display IS NULL) OR
                       (view='short' AND more IS NOT NULL AND display IS NOT NULL))
            ) WITHOUT ROWID""")
            db.execute(f"""CREATE TABLE decisions (
                sequence INTEGER PRIMARY KEY CHECK(sequence BETWEEN 1 AND {_MAX_SEQUENCE}),
                conversation TEXT NOT NULL UNIQUE REFERENCES conversations(conversation),
                stage TEXT NOT NULL CHECK(stage IN ('short','all','expanded')),
                selection TEXT
            )""")
        return cls(path)

    def __init__(self, path: str | Path):
        """Reopen a queue. A missing database must never silently start a new history."""
        self.path = _path(path)
        with _open(self.path, write=False) as db:
            self._identity = _identity(db)

    @contextmanager
    def _transaction(self, *, write=False) -> Iterator[sqlite3.Connection]:
        with _open(self.path, write=write) as db:
            if _identity(db) != self._identity:
                raise WireError(_ERROR)
            yield db

    def register(
        self,
        conversation: str,
        menu_bytes: bytes,
        journal: Journal,
        request: str,
        *,
        writer: str,
        view: str,
        latest: _Latest,
    ) -> None:
        """Save the verified opening once. Repeating registration never restarts it."""
        _conversation(conversation)
        with self._transaction(write=True) as db:
            verify_correction_choices(
                menu_bytes, journal, request, writer=writer, view=view, latest=latest
            )
            existing = db.execute(
                "SELECT menu FROM conversations WHERE conversation=?", (conversation,)
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO conversations(conversation,view,menu) VALUES(?,?,?)",
                    (conversation, view, menu_bytes),
                )
            elif existing["menu"] != menu_bytes:
                raise WireError("conversation already bound to a different opening")

    def submit(
        self,
        submission_bytes: bytes,
        journal: Journal,
        request: str,
        selection: str | None,
        *,
        conversation: str,
        stage: str,
        writer: str,
        latest: _Latest,
    ) -> dict:
        """Verify even retries under the writer lock. Return only after the transaction commits."""
        reply = read_correction_submission(submission_bytes, conversation=conversation, stage=stage)
        if selection is not None and type(selection) is not str:
            raise WireError("expected the original correction choice")
        opts = dict(writer=writer, latest=latest)
        with self._transaction(write=True) as db:
            row = _lookup(db, conversation)
            menu, more, display = row["menu"], row["more"], row["display"]
            sequence = row["sequence"]
            if stage == "short" and selection == "all":
                if row["view"] != "short" or (sequence is not None and more is None):
                    raise WireError("cannot expand this conversation")
                current = expand_correction_choices(menu, reply, journal, request, **opts)
                data = canonical(current).encode()
                if more is None:
                    db.execute(
                        "UPDATE conversations SET more=?, display=? WHERE conversation=?",
                        (reply, data, conversation),
                    )
                    outcome = "expanded"
                elif more == reply and display == data:
                    outcome = "duplicate"
                else:
                    raise WireError("different correction expansion")
                # A delayed retry of Show all never acknowledges a later final answer.
                sequence = None
            else:
                active = "expanded" if more is not None else row["view"]
                if stage != active:
                    raise WireError("unexpected correction stage")
                if stage == "expanded":
                    verify_expanded_choice(
                        reply, display, menu, more, journal, request, selection, **opts
                    )
                else:
                    verify_correction_choice(
                        reply, menu, journal, request, selection, view=stage, **opts
                    )
                if sequence is None:
                    cursor = db.execute(
                        "INSERT INTO decisions(conversation,stage,selection) VALUES(?,?,?)",
                        (conversation, stage, selection),
                    )
                    sequence = cursor.lastrowid
                    outcome = "recorded"
                elif row["stage"] == stage and row["selection"] == selection:
                    # Verification above requires the unique canonical reply for these inputs.
                    outcome = "duplicate"
                else:
                    raise WireError("different choice already recorded")
        return dict(conversation=conversation, stage=stage, outcome=outcome, sequence=sequence)

    def status(self, conversation: str) -> dict:
        """Inspect persisted progress without treating it as current display permission."""
        _conversation(conversation)
        with self._transaction() as db:
            row = _lookup(db, conversation)
            stage = "expanded" if row["more"] is not None else row["view"]
            if row["sequence"] is not None:
                stage = "recorded"
            return dict(stage=stage, sequence=row["sequence"])

    def entries(self, *, after: int = 0, limit: int = 50) -> list[dict]:
        """Read a page of historical decisions in commit order, without consuming them."""
        if (
            type(after) is not int
            or not 0 <= after <= _MAX_SEQUENCE
            or type(limit) is not int
            or not 1 <= limit <= 100
        ):
            raise WireError("expected a nonnegative queue cursor and a limit of 1 to 100")
        with self._transaction() as db:
            rows = db.execute(
                """SELECT sequence, conversation, stage, selection FROM decisions
                   WHERE sequence > ? ORDER BY sequence LIMIT ?""",
                (after, limit),
            )
            return [dict(row) for row in rows]
