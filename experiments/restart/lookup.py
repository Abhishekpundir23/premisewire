"""App-owned lookup control. Both applications rely on the same fresh review authority."""

import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.recheck import MAX_REVIEWS
from premisewire.review_refs import MAX_DRAFT, review_values

_SCHEMA = """CREATE TABLE handles (
    id TEXT PRIMARY KEY NOT NULL, epoch TEXT NOT NULL, note TEXT NOT NULL, field TEXT NOT NULL
)"""


def _generation(host):
    # The ticket file binds the entire ordered queue, including unrequested notes.
    path = Path(host["pending"])
    limit = 4096 * MAX_REVIEWS
    if not path.is_file():
        raise WireError("missing pending tickets")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise WireError("pending tickets too large")
    key = [host["case_id"], host["reviewer"], host["expected"]]
    return sha256(canonical(key).encode() + data.removesuffix(b"\n")).hexdigest()


def _fresh(slots, host):
    try:
        epoch = _generation(host)
        values = review_values(slots, **host)
        if _generation(host) != epoch:
            raise WireError("review queue changed")
        return epoch, values
    except WireError:
        raise
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise WireError("unavailable review inputs") from exc


@contextmanager
def _registry(mapping: Path, *, write: bool):
    if (
        not isinstance(mapping, (str, Path))
        or str(mapping) in ("", "-", ":memory:")
        or "\x00" in str(mapping)
    ):
        raise WireError("expected a local mapping database")
    try:
        path = Path(mapping).absolute()
        if write:
            try:
                path.touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                pass
        mode = "rw" if write else "ro"
        connection = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)
        with closing(connection) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            tables = db.execute("SELECT sql FROM sqlite_master WHERE type='table'").fetchall()
            if write and not tables:
                db.execute(_SCHEMA)
            elif tables != [(_SCHEMA,)]:
                raise WireError("unexpected mapping schema")
            yield db
    except (sqlite3.Error, OSError, UnicodeError) as exc:
        raise WireError("mapping unavailable") from exc


def issue(mapping: Path, slots: list[dict], **host) -> list[str]:
    """Commit the entire offer or leave no new mappings."""
    epoch, values = _fresh(slots, host)
    handles = [secrets.token_urlsafe(16) for _ in values]
    with _registry(mapping, write=True) as db:
        db.executemany(
            "INSERT INTO handles VALUES (?, ?, ?, ?)",
            [(key, epoch, v["id"], v["field"]) for key, v in zip(handles, values, strict=True)],
        )
    return handles


def resolve(mapping: Path, draft: bytes, slots: list[dict], **host) -> list[dict]:
    """Check every mapping against one read snapshot and a fresh host selection."""
    if type(draft) is not bytes or len(draft) > MAX_DRAFT:
        raise WireError("expected a bounded lookup draft")
    keys = decode(draft)
    if (
        type(slots) is not list
        or type(keys) is not list
        or not 1 <= len(keys) <= 2 * MAX_REVIEWS
        or len(keys) != len(slots)
        or any(type(k) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{22}", k) for k in keys)
        or canonical(keys).encode() != draft.removesuffix(b"\n")
    ):
        raise WireError("invalid lookup draft")
    with _registry(mapping, write=False) as db:
        rows = [
            db.execute("SELECT epoch, note, field FROM handles WHERE id=?", (k,)).fetchone()
            for k in keys
        ]
        epoch, values = _fresh(slots, host)
        if rows != [(epoch, v["id"], v["field"]) for v in values]:
            raise WireError("lookup does not match current selection")
    return values
