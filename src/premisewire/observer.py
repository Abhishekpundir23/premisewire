"""Receive authorized prefixes of a single GitHub run's capture history offline."""

import sqlite3
from pathlib import Path

from .challenge import _pin
from .github import _relation, _restore
from .model import WireError
from .protocol import MAX_PACKET, _hash, canonical, decode
from .tracked import TrackedTurnStore, _case, _head

_FORMAT = "premisewire/run-feed/1"
MAX_SAMPLES = 256

# Keep only fingerprints and outage markers. The short history lets us distinguish
# a delayed prefix from a conflicting branch, even after a restart.
_STREAMS = """CREATE TABLE IF NOT EXISTS observer_streams (
    case_id TEXT PRIMARY KEY NOT NULL REFERENCES heads(case_id),
    pins TEXT NOT NULL,
    digest TEXT NOT NULL
)"""
# TrackedTurnStore.publish uses INSERT ... ON CONFLICT. Protect the managed
# case from that path, including publishers from before observer support.
_GUARD = """CREATE TRIGGER IF NOT EXISTS observer_owns_case
    BEFORE INSERT ON heads
    WHEN EXISTS (SELECT 1 FROM observer_streams WHERE case_id=NEW.case_id)
    BEGIN SELECT RAISE(ABORT, 'case managed by run observer'); END"""


def _bounded(value: object) -> bytes:
    try:
        data = canonical(value).encode()
    except (TypeError, ValueError, RecursionError) as exc:
        raise WireError("invalid run feed JSON") from exc
    if len(data) >= MAX_PACKET:
        raise WireError("run feed including newline must fit in 8 MiB")
    return data


def _count(values: list) -> None:
    if type(values) is not list or not 1 <= len(values) <= MAX_SAMPLES:
        raise WireError(f"expected 1 to {MAX_SAMPLES} samples")


def _digest(case_id: str, pins: list) -> str:
    return _hash([_FORMAT, case_id, pins])


def _build(case_id: str, samples: list) -> tuple[dict, list]:
    _count(samples)
    if samples[0] is None:
        raise WireError("start a run feed with an available capture")
    last = None
    seen: dict[int, int] = {}
    history = []
    pins = []
    for sample in samples:
        if sample is None:
            capture = pin = None
        else:
            capture, _ = _restore(sample)
            if last is not None:
                _relation(last, capture)
            # The pairwise relation checks adjacent attempts. Also prevent
            # borrowing a job from an older, non-adjacent attempt.
            attempt = capture["attempt"]
            for job in capture["jobs"].values():
                key = job["id"]
                if key is not None and seen.setdefault(key, attempt) != attempt:
                    raise WireError("job ID reused across attempts")
            last = capture
            pin = capture["fingerprint"]
        # A repeated poll is not a new revision. Recovery from an outage is.
        if not pins or pins[-1] != pin:
            pins.append(pin)
            history.append(capture)
    return dict(format=_FORMAT, case=case_id, samples=history, digest=_digest(case_id, pins)), pins


def build_feed(*, case_id: str, samples: list[dict | None]) -> dict:
    """For a trusted collector with a serial capture history. None denotes an outage.

    Send the returned digest via an independent trusted channel. Never derive
    authorization from a delivery, its timestamp, or its position in a queue.
    """
    _case(case_id)
    _count(samples)
    feed, _ = _build(case_id, decode(_bounded(samples)))
    _bounded(feed)
    return feed


def _verify(feed: dict | str | bytes, case_id: str, expected: str) -> list:
    _pin(expected)
    if isinstance(feed, dict):
        feed = _bounded(feed)
    if not isinstance(feed, str | bytes):
        raise WireError("expected a run feed")
    data = decode(feed)
    wire = feed.encode() if isinstance(feed, str) else feed
    if not isinstance(data, dict) or set(data) != {"format", "case", "samples", "digest"}:
        raise WireError("invalid run feed fields")
    if data["format"] != _FORMAT or data["case"] != case_id:
        raise WireError("unexpected run feed format or case")
    if data["digest"] != expected:
        raise WireError("run feed does not match the authorized digest")
    rebuilt, pins = _build(case_id, data["samples"])
    if rebuilt["digest"] != expected or _bounded(rebuilt) != wire.removesuffix(b"\n"):
        raise WireError("run feed does not match the recomputed history")
    return pins


def _current(db: sqlite3.Connection, case_id: str) -> list:
    row = db.execute(
        "SELECT pins, digest FROM observer_streams WHERE case_id=?", (case_id,)
    ).fetchone()
    if row is None:
        if db.execute("SELECT 1 FROM heads WHERE case_id=?", (case_id,)).fetchone():
            raise WireError("cannot adopt an existing manual publication")
        return []
    head = _head(db, case_id)
    pins = decode(row["pins"])
    _count(pins)
    if (
        head["revision"] != len(pins)
        or head["fingerprint"] != pins[-1]
        or row["digest"] != _digest(case_id, pins)
    ):
        raise WireError("inconsistent stored run history")
    return pins


class RunObserver:
    """Apply complete, independently pinned prefixes to a local tracked turn store."""

    def __init__(self, path: str | Path):
        self._store = TrackedTurnStore(path)

    def head(self, *, case_id: str) -> dict:
        """Current revision, fingerprint and accepted history digest."""
        _case(case_id)
        with self._store._transaction() as db:
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_streams'"
            ).fetchone():
                pins = _current(db, case_id)
                if pins:
                    return _head(db, case_id) | dict(digest=_digest(case_id, pins))
            raise WireError("no observed history for this case")

    def apply(self, feed: dict | str | bytes, *, case_id: str, expected: str) -> dict:
        """Match the common prefix and publish only the newest observation atomically."""
        _case(case_id)
        incoming = _verify(feed, case_id, expected)
        with self._store._transaction() as db:
            db.execute(_STREAMS)
            db.execute(_GUARD)
            current = _current(db, case_id)
            common = min(len(current), len(incoming))
            if current[:common] != incoming[:common]:
                raise WireError("conflicting run history for this case")
            if len(incoming) > len(current):
                values = (len(incoming), incoming[-1], case_id)
                if current:
                    db.execute("UPDATE heads SET revision=?,fingerprint=? WHERE case_id=?", values)
                else:
                    db.execute(
                        "INSERT INTO heads(revision,fingerprint,case_id) VALUES(?,?,?)", values
                    )
                db.execute(
                    """INSERT INTO observer_streams(case_id,pins,digest) VALUES(?,?,?)
                       ON CONFLICT(case_id) DO UPDATE SET pins=excluded.pins,digest=excluded.digest""",
                    (case_id, canonical(incoming), expected),
                )
                current = incoming
                outcome = "advanced"
            else:
                outcome = "delayed" if len(incoming) < len(current) else "duplicate"
            return _head(db, case_id) | dict(outcome=outcome, digest=_digest(case_id, current))
