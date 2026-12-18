"""Receive full or incremental histories of one authorized GitHub run offline."""

import sqlite3
from pathlib import Path

from .challenge import _pin
from .github import _relation, _restore
from .model import WireError
from .protocol import MAX_PACKET, _hash, canonical, decode
from .tracked import TrackedTurnStore, _case, _head, _revision

_FORMAT = "premisewire/run-feed/1"
_DELTA = "premisewire/run-delta/1"
MAX_SAMPLES = 256
_Message = dict | str | bytes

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


def _rebuild(samples: list) -> list:
    """Derive each capture and receipt once from an untrusted list of records."""
    return [None if sample is None else _restore(sample)[0] for sample in samples]


def _assemble(case_id: str, captures: list) -> tuple[dict, list]:
    """Check order across freshly rebuilt captures, including the splice boundary."""
    _count(captures)
    if captures[0] is None:
        raise WireError("start a run feed with an available capture")
    last = None
    seen: dict[int, int] = {}
    history = []
    pins = []
    for capture in captures:
        if capture is None:
            pin = None
        else:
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
    feed, _ = _assemble(case_id, _rebuild(decode(_bounded(samples))))
    _bounded(feed)
    return feed


class NeedFullFeed(WireError):
    """Receiver lacks an acknowledged prefix. Ask the collector for a full feed."""


def _message(value: _Message) -> dict:
    if isinstance(value, dict):
        value = _bounded(value)
    if not isinstance(value, str | bytes):
        raise WireError("expected a run feed message")
    data = decode(value)
    wire = value.encode() if isinstance(value, str) else value
    if not isinstance(data, dict) or _bounded(data) != wire.removesuffix(b"\n"):
        raise WireError("expected a canonical run feed message")
    return data


def _checked(feed: _Message, *, authorized: tuple[str, str] | None = None) -> tuple[dict, list]:
    data = _message(feed)
    if set(data) != {"format", "case", "samples", "digest"} or data["format"] != _FORMAT:
        raise WireError("invalid run feed fields")
    if authorized is not None and (data["case"], data["digest"]) != authorized:
        raise WireError("run feed does not match the authorized case and digest")
    _count(data["samples"])
    rebuilt, pins = _assemble(_case(data["case"]), _rebuild(data["samples"]))
    # Each capture has been rebuilt by _restore. Reject repeated samples on the wire.
    if rebuilt["digest"] != data["digest"] or len(pins) != len(data["samples"]):
        raise WireError("run feed does not match the recomputed history")
    return rebuilt, pins


def _source_prefix(feed, since):
    if type(since) is not dict or set(since) != {"case", "revision", "fingerprint", "digest"}:
        raise WireError("expected an observer head")
    offset = _revision(since["revision"])
    full, pins = _checked(feed)
    case_id = full["case"]
    if (
        _case(since["case"]) != case_id
        or offset > len(pins)
        or since["fingerprint"] != pins[offset - 1]
        or since["digest"] != _digest(case_id, pins[:offset])
    ):
        raise WireError("acknowledgement does not match the source history")
    return full, offset, since["digest"]


def feed_delta(feed: _Message, *, since: dict) -> dict:
    """Send only captures after an exact acknowledged head of this trusted feed."""
    full, offset, base = _source_prefix(feed, since)
    delta = dict(
        format=_DELTA,
        case=full["case"],
        offset=offset,
        base=base,
        digest=full["digest"],
        samples=full["samples"][offset:],
    )
    _bounded(delta)
    return delta


def _extension(packet, base, case_id, expected, kind, field):
    """Compare with the trusted target pin and check the acknowledged prefix."""
    _case(case_id)
    _pin(expected)
    data = _message(packet)
    if (
        set(data) != {"format", "case", "offset", "base", "digest", field}
        or data["format"] != kind
        or data["case"] != case_id
        or data["digest"] != expected
    ):
        raise WireError("unexpected run update fields, case or authorized digest")
    offset = _revision(data["offset"])
    _pin(data["base"])
    samples = data[field]
    if not isinstance(samples, list) or offset + len(samples) > MAX_SAMPLES:
        raise WireError("invalid run update length")
    if base is None:
        raise NeedFullFeed("missing cached history, request the full feed")
    cached, prior = _checked(base)
    if cached["case"] != case_id:
        raise WireError("wrong case for cached history")
    if len(prior) < offset:
        raise NeedFullFeed("cached history is behind, request the full feed")
    if data["base"] != _digest(case_id, prior[:offset]):
        raise WireError("run update base conflicts with cached history")

    return cached["samples"][:offset], prior, samples


def _join(prefix, prior, samples, case_id, expected):
    # _extension has already rebuilt the prefix within this call. Only pass a
    # suffix reconstructed by _rebuild (delta) or from raw job rows (patch).
    offset = len(prefix)
    # Recheck the boundary, including outages, earlier job IDs and the normalized
    # sample count. Neither digest alone proves that the splice is valid.
    full, pins = _assemble(case_id, prefix + samples)
    if full["digest"] != expected or len(pins) != offset + len(samples):
        raise WireError("run update does not match the authorized history")
    _bounded(full)
    _match(prior, pins)
    return full, pins, offset


def _restore_delta(
    delta: _Message, base: _Message | None, case_id: str, expected: str
) -> tuple[dict, list, int]:
    prefix, prior, samples = _extension(delta, base, case_id, expected, _DELTA, "samples")
    return _join(prefix, prior, _rebuild(samples), case_id, expected)


def restore_feed(delta: _Message, *, base: _Message | None, case_id: str, expected: str) -> dict:
    """Reconstruct the packet's target, which can be older than the local cache."""
    return _restore_delta(delta, base, case_id, expected)[0]


def _match(current: list, incoming: list) -> None:
    common = min(len(current), len(incoming))
    if current[:common] != incoming[:common]:
        raise WireError("conflicting run history for this case")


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
    """Publish independently pinned histories to a local tracked turn store."""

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

    def apply(self, feed: _Message, *, case_id: str, expected: str) -> dict:
        """Match the common prefix and publish only the newest observation atomically."""
        _case(case_id)
        _pin(expected)
        _, incoming = _checked(feed, authorized=(case_id, expected))
        return self._publish(case_id, incoming, expected, 0)

    def apply_delta(
        self, delta: _Message, *, base: _Message | None, case_id: str, expected: str
    ) -> dict:
        """Check the cached evidence and the durable prefix before advancing the case."""
        _, incoming, offset = _restore_delta(delta, base, case_id, expected)
        return self._publish(case_id, incoming, expected, offset)

    def apply_patch(
        self, patch: _Message, *, base: _Message | None, case_id: str, expected: str
    ) -> dict:
        """Rebuild the target and publish only against a matching committed prefix."""
        from .run_patch import _restore_patch

        _, incoming, offset = _restore_patch(patch, base, case_id, expected)
        return self._publish(case_id, incoming, expected, offset)

    def _publish(self, case_id: str, incoming: list, expected: str, offset: int) -> dict:
        with self._store._transaction() as db:
            db.execute(_STREAMS)
            db.execute(_GUARD)
            current = _current(db, case_id)
            _match(current, incoming)
            if len(current) < offset:
                raise NeedFullFeed("committed history is behind, request the full feed")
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
