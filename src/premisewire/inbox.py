"""One durable completion per request in a trusted, single-network SQLite file."""

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .acceptance import _AUTHORITY, _accepted, _archive_ack, _enable_authority, _names, _unconfirmed
from .checkpoint import (
    GUARDED_APPLICATION,
    SCOPES,
    _enable_guard,
    _gate,
    _has_guard,
    _index,
    _parse_packet,
)
from .followup import _action
from .handoff import (
    HANDOFF_APPLICATION,
    _ack,
    _enable,
    _notice,
    _outstanding,
    _resolution,
    _retirement,
    _route,
)
from .model import WireError
from .network import (
    _capture,
    _check_prefixes,
    _compare_captures,
    _pair,
    _parse_network,
    _scope,
    _unavailable,
)
from .protocol import NAME, canonical
from .reply import _delivery, _issue, _matches

_APPLICATION = 0x50574931  # PWI1


def _initialize(db: sqlite3.Connection) -> None:
    db.execute(f"PRAGMA application_id = {_APPLICATION}")
    db.execute("""CREATE TABLE checkpoint (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        context TEXT NOT NULL)""")
    db.execute("""CREATE TABLE requests (
        request TEXT PRIMARY KEY NOT NULL,
        context TEXT NOT NULL,
        completion TEXT,
        superseded_by TEXT REFERENCES requests(request),
        CHECK (completion IS NULL OR superseded_by IS NULL))""")
    db.execute("""CREATE INDEX pending ON requests(request)
                  WHERE completion IS NULL AND superseded_by IS NULL""")


def _head(db: sqlite3.Connection) -> tuple[int, dict]:
    row = db.execute("SELECT revision, context FROM checkpoint WHERE singleton=1").fetchone()
    if row is None:
        raise WireError("publish a trusted checkpoint first")
    return row[0], json.loads(row[1])


def _expect(expected: int, actual: int) -> None:
    if type(expected) is not int or expected != actual:
        raise WireError(f"expected revision must match the inbox revision ({actual})")


def _checkpoint(revision: int, capture: dict) -> dict:
    return {
        "revision": revision,
        "snapshot": capture["fingerprint"],
        "unavailable": capture["unavailable"],
    }


@dataclass(frozen=True, slots=True)
class _Request:
    context: dict
    completion: dict | None = None
    superseded_by: str | None = None

    def status(self) -> dict:
        issued = self.context["issued"]
        result = {
            "request": issued["request"],
            "node": issued["node"],
            "state": "pending" if self.completion is None else "completed",
            "completion": self.completion,
        }
        for key in ("notify", "receive", "guard", "ordered", "replaces", "authority", "archive"):
            if key in self.context:
                result[key] = self.context[key]
        if self.superseded_by is not None:
            result.update(state="superseded", superseded_by=self.superseded_by)
        return result


def _lookup(db: sqlite3.Connection, request: str) -> _Request:
    if not isinstance(request, str) or not NAME.fullmatch(request):
        raise WireError("expected a lowercase request identifier of at most 48 characters")
    row = db.execute(
        "SELECT context, completion, superseded_by FROM requests WHERE request=?", (request,)
    ).fetchone()
    if row is None:
        raise WireError("unknown request")
    return _Request(json.loads(row[0]), None if row[1] is None else json.loads(row[1]), row[2])


def _replace(db: sqlite3.Connection, old: _Request, context: dict) -> None:
    previous = context["replaces"]
    issued = context["issued"]
    if any(
        old.context.get(k) != context.get(k) for k in ("notify", "receive", "authority", "archive")
    ):
        raise WireError("replacement requires the same notification role and destination")
    if any(old.context.get(k) != context.get(k) for k in ("guard", "ordered")):
        raise WireError("replacement requires the same checkpoint scope and ordering")
    original = old.context["issued"]
    if any(issued[k] != original[k] for k in ("node", "before_snapshot")):
        raise WireError("replacement requires the same target and baseline")
    changed = db.execute(
        """UPDATE requests SET superseded_by=? WHERE request=?
           AND completion IS NULL AND superseded_by IS NULL""",
        (issued["request"], previous),
    )
    if changed.rowcount != 1:
        raise WireError("only a pending request can be replaced")


def _recheck(context: dict, capture: dict) -> dict:
    # At registration every input in the target's dependency graph was present.
    # Each link contributes to the receipt, including alternate supporting paths.
    issued, local = context["issued"], context["local"]
    nodes = capture["nodes"]
    latest = nodes[issued["node"]]
    missing = sorted(local.keys() & set(capture["unavailable"]))
    origins = sorted(name for name in local if local[name] != nodes[name]["local"])
    action = _action(latest["status"], latest["receipt"] == issued["before_receipt"], bool(missing))
    return _delivery(issued, capture, action, origins, missing)


def _check_page(after: str | None, limit: int) -> None:
    if after is not None and (not isinstance(after, str) or not NAME.fullmatch(after)):
        raise WireError("expected a request identifier after which to resume")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise WireError("page size must be between 1 and 1000")


def _record(
    db: sqlite3.Connection,
    saved: _Request,
    expected_revision: int | None,
    checkpoint: dict | None = None,
) -> dict:
    """Only call after matching the complete incoming message under the writer lock."""
    context, completion = saved.context, saved.completion
    request = context["issued"]["request"]
    revision, head = _head(db)
    if expected_revision is not None:
        _expect(expected_revision, revision)
    delivery = _recheck(context, head["capture"])
    if ("guard" in context) != (checkpoint is not None):
        raise WireError("checkpoint required exactly for guarded requests")
    gate = _gate(db, context, head["capture"], checkpoint) if checkpoint is not None else None
    if saved.superseded_by is not None:
        outcome = "superseded"
    elif completion is not None:
        outcome = "duplicate"
    elif gate is not None and gate["state"] != "ready":
        outcome = "held"
    elif not delivery["current"]:
        outcome = delivery["state"]
    else:
        completion = {"revision": revision, "delivery": delivery}
        if gate is not None:
            completion["checkpoint"] = gate["checkpoint"]
            if "epoch" in gate:
                completion["epoch"] = gate["epoch"]
        changed = db.execute(
            """UPDATE requests SET completion=? WHERE request=?
               AND completion IS NULL AND superseded_by IS NULL""",
            (canonical(completion), request),
        )
        if changed.rowcount != 1:
            raise WireError("could not record a unique completion")
        if "notify" in context:
            db.execute(
                "INSERT INTO outbox(request, destination) VALUES (?, ?)",
                (request, context["notify"]),
            )
        if "authority" in context:
            db.execute(
                "INSERT INTO archive_queue(request,destination) VALUES (?,?)",
                (request, context["archive"]),
            )
        outcome = "recorded"
    result = {
        "outcome": outcome,
        "revision": revision,
        "delivery": delivery,
        "completion": completion,
    }
    if "authority" in context:
        result["acceptance"] = _accepted(context, completion)
    if gate is not None:
        result["gate"] = gate
    if saved.superseded_by is not None:
        result["superseded_by"] = saved.superseded_by
    return result


class ReplyInbox:
    """Advance a trusted checkpoint and record at most one local result per request.

    The host controls this file, publishes trusted histories and authenticates
    peers. Each operation opens a separate connection. Remote messages never
    choose a local request, a destination or an authoritative checkpoint.
    """

    def __init__(self, path: str | Path):
        if not isinstance(path, (str, Path)) or str(path) in ("", ":memory:", "-"):
            raise WireError("an inbox requires a persistent filename")
        self.path = Path(path).absolute()

    @contextmanager
    def _transaction(self, *, write=False, create=False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if create else "rw"
        try:
            connection = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True, timeout=10)
            with closing(connection) as db, db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                app = db.execute("PRAGMA application_id").fetchone()[0]
                if app not in (_APPLICATION, HANDOFF_APPLICATION, GUARDED_APPLICATION, _AUTHORITY):
                    if (
                        app
                        or not create
                        or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                    ):
                        raise WireError("expected a PremiseWire reply inbox")
                    _initialize(db)
                yield db
        except sqlite3.Error as error:
            raise WireError(f"inbox database: {error}") from error

    def publish(
        self, source: str, *, expected_revision: int, unavailable: Iterable[str] = ()
    ) -> dict:
        """Install a successor of the current checkpoint. Use revision 0 to initialize."""
        if type(expected_revision) is not int or expected_revision < 0:
            raise WireError("expected a nonnegative integer revision")
        network = _parse_network(source)
        capture = _capture(network, _unavailable(network, unavailable))
        cursors = {name: node.log.cursor() for name, node in network.nodes.items()}
        data = canonical({"capture": capture, "cursors": cursors})
        with self._transaction(write=True, create=expected_revision == 0) as db:
            row = db.execute(
                "SELECT revision, context FROM checkpoint WHERE singleton=1"
            ).fetchone()
            revision = 0 if row is None else row[0]
            _expect(expected_revision, revision)
            if row is not None:
                old = json.loads(row[1])
                prior = old["capture"]
                if prior["fingerprint"] == capture["fingerprint"]:
                    return _checkpoint(revision, prior)
                prefixes = {
                    name: [node["goal"], node["uses"], node["policy"], old["cursors"][name]]
                    for name, node in prior["nodes"].items()
                }
                _check_prefixes(prior["name"], prefixes, network)
            if _has_guard(db):
                _index(db, network)
            db.execute(
                """INSERT INTO checkpoint VALUES (1, ?, ?)
                   ON CONFLICT(singleton) DO UPDATE SET
                   revision=excluded.revision, context=excluded.context""",
                (revision + 1, data),
            )
            return _checkpoint(revision + 1, capture)

    def checkpoint(self) -> dict:
        """Read the current publication revision and snapshot fingerprint."""
        with self._transaction() as db:
            revision, context = _head(db)
            return _checkpoint(revision, context["capture"])

    def register(
        self,
        before: str,
        reviewed: str,
        node: str,
        *,
        request: str,
        unavailable: Iterable[str] = (),
        replaces: str | None = None,
        notify: str | None = None,
        receive: str | None = None,
        guard: str | None = None,
        ordered: bool = False,
        authority: str | None = None,
        archive: str | None = None,
    ) -> dict:
        """Bind a new ID, optionally replacing a pending review in the same transaction."""
        old, middle = _pair(before, reviewed)
        start = _capture(old, set())
        at_review = _capture(middle, _unavailable(middle, unavailable))
        issued = _issue(_compare_captures(start, at_review, middle), node, request)
        local = {name: at_review["nodes"][name]["local"] for name in _scope(middle, node)}
        context = {"issued": issued, "local": local, **_route(notify, receive)}
        if authority is not None or archive is not None:
            _names(authority, archive)
            if notify is not None or receive is not None:
                raise WireError("an authority archive cannot also route a live notice")
            context.update(authority=authority, archive=archive)
        if type(ordered) is not bool or (ordered and guard is None):
            raise WireError("ordered receipt requires a checkpoint scope")
        if ordered:
            context["ordered"] = True
        if guard is not None:
            if receive is None or not isinstance(guard, str) or guard not in SCOPES:
                raise WireError("a valid checkpoint scope requires a receiving request")
            context["guard"] = guard
        if replaces is not None:
            if not isinstance(replaces, str) or not NAME.fullmatch(replaces) or replaces == request:
                raise WireError("expected a distinct request identifier to replace")
            context["replaces"] = replaces
        with self._transaction(write=True) as db:
            previous = _lookup(db, replaces) if replaces is not None else None
            if ordered:
                # Even a late check on a retired ID can carry a newer authority
                # observation. Share one counter across the replacement chain.
                context["epoch_root"] = (
                    previous.context.get("epoch_root", request) if previous else request
                )
            if db.execute("SELECT 1 FROM requests WHERE request=?", (request,)).fetchone():
                existing = _lookup(db, request)
                if existing.context != context:
                    raise WireError("request ID already bound to a different review")
                return existing.status()
            _, head = _head(db)
            if head["capture"]["fingerprint"] != issued["reviewed_snapshot"]:
                raise WireError("review differs from the published checkpoint")
            if notify is not None or receive is not None or authority is not None:
                _enable(db)
            if authority is not None:
                _enable_authority(db, authority)
            if guard is not None:
                _enable_guard(db, middle)
            db.execute(
                "INSERT INTO requests (request, context) VALUES (?, ?)",
                (request, canonical(context)),
            )
            if previous is not None:
                _replace(db, previous, context)
            return _Request(context).status()

    def status(self, request: str) -> dict:
        """Read the historical record, without granting it any current authority."""
        with self._transaction() as db:
            return _lookup(db, request).status()

    def pending(self, *, after: str | None = None, limit: int = 100) -> dict:
        """Recover open IDs and review pins in lexical order, one page at a time."""
        _check_page(after, limit)
        with self._transaction() as db:
            rows = db.execute(
                """SELECT context FROM requests WHERE completion IS NULL
                   AND superseded_by IS NULL AND request > ? ORDER BY request LIMIT ?""",
                (after or "", limit + 1),
            ).fetchall()
            fields = ("request", "node", "before_snapshot", "reviewed_snapshot")
            requests = []
            for (data,) in rows[:limit]:
                issued = json.loads(data)["issued"]
                requests.append({field: issued[field] for field in fields})
            return {
                "requests": requests,
                "next": requests[-1]["request"] if len(rows) > limit else None,
            }

    def deliver(
        self, reply: dict | str | bytes, *, request: str, expected_revision: int | None = None
    ) -> dict:
        """Recheck and conditionally record once, under the same writer lock.

        A duplicate reports both the immutable original result and a fresh
        delivery check. Only 'recorded' created a completion in this call.
        """
        with self._transaction(write=True) as db:
            saved = _lookup(db, request)
            if "receive" in saved.context:
                raise WireError("this request requires a notice")
            if not _matches(reply, saved.context["issued"]):
                raise WireError("reply differs from the expected request, target or review")
            return _record(db, saved, expected_revision)

    def outbox(self, *, after: str | None = None, limit: int = 100) -> dict:
        """List completed requests awaiting acknowledgement, including held notices."""
        _check_page(after, limit)
        with self._transaction() as db:
            rows = _outstanding(db, after or "", limit + 1)
            return {
                "requests": rows[:limit],
                "next": rows[limit - 1]["request"] if len(rows) > limit else None,
            }

    def prepare_notice(self, request: str) -> dict:
        """Recheck the sender's evidence on every attempt. Never consume on read."""
        with self._transaction() as db:
            saved = _lookup(db, request)
            notice = _notice(saved.context, "notify")
            if saved.completion is None:
                raise WireError("a notice requires a completed request")
            revision, head = _head(db)
            check = _recheck(saved.context, head["capture"])
            state = _resolution(db, request)
            if state is None:
                state = "ready" if check["current"] else check["state"]
            return {
                "state": state,
                "revision": revision,
                "delivery": check,
                "notice": notice if state == "ready" else None,
            }

    def receive_notice(
        self,
        notice: dict | str | bytes,
        *,
        request: str,
        expected_revision: int | None = None,
        checkpoint: dict | str | bytes | None = None,
    ) -> dict:
        """Check the notice and a guarded request's independent authority checkpoint."""
        pin = None if checkpoint is None else _parse_packet(checkpoint)
        with self._transaction(write=True) as db:
            saved = _lookup(db, request)
            expected = _notice(saved.context, "receive")
            if not _matches(notice, expected):
                raise WireError("notice differs from the expected destination or review")
            result = _record(db, saved, expected_revision, pin)
            result["ack"] = _ack(expected) if result["completion"] is not None else None
            if saved.superseded_by is not None:
                result["retirement"] = _retirement(expected)
            return result

    def notice_ack(self, request: str) -> dict | None:
        """Look up a historical acknowledgement without attempting any delivery."""
        with self._transaction() as db:
            saved = _lookup(db, request)
            notice = _notice(saved.context, "receive")
            return _ack(notice) if saved.completion is not None else None

    def notice_retirement(self, request: str) -> dict | None:
        """Report an unrecorded request permanently closed by a replacement."""
        with self._transaction() as db:
            saved = _lookup(db, request)
            notice = _notice(saved.context, "receive")
            return _retirement(notice) if saved.superseded_by is not None else None

    def acknowledge(self, ack: dict | str | bytes, *, request: str) -> dict:
        """Confirm an authenticated recipient's commit, even after evidence changes."""
        return self._resolve(ack, request, "acknowledged")

    def retire_notice(self, retirement: dict | str | bytes, *, request: str) -> dict:
        """Stop attempts for a recipient-superseded ID, without claiming receipt."""
        return self._resolve(retirement, request, "retired")

    def _resolve(self, wire: dict | str | bytes, request: str, outcome: str) -> dict:
        with self._transaction(write=True) as db:
            saved = _lookup(db, request)
            notice = _notice(saved.context, "notify")
            expected = _ack(notice) if outcome == "acknowledged" else _retirement(notice)
            if saved.completion is None or not _matches(wire, expected):
                raise WireError(f"expected {expected['format']} for this completed request")
            previous = _resolution(db, request)
            if previous is not None:
                if previous != outcome:
                    raise WireError("conflicting recipient outcomes for this request")
                return {"request": request, "outcome": "duplicate"}
            db.execute("UPDATE outbox SET resolution=? WHERE request=?", (outcome, request))
            return {"request": request, "outcome": outcome}

    def acceptance(self, request: str) -> dict | None:
        """Recover the original authority record, independent of the latest publication."""
        with self._transaction() as db:
            saved = _lookup(db, request)
            return _accepted(saved.context, saved.completion)

    def unconfirmed(self, *, after: str | None = None, limit: int = 100) -> dict:
        """Page through authority decisions whose archive has yet to confirm storage."""
        _check_page(after, limit)
        with self._transaction() as db:
            rows = _unconfirmed(db, after or "", limit + 1)
            return {
                "requests": rows[:limit],
                "next": rows[limit - 1]["request"] if len(rows) > limit else None,
            }

    def confirm(self, ack: dict | str | bytes, *, request: str) -> dict:
        """Mark archival confirmed, without changing the decision or issuing a new one."""
        with self._transaction(write=True) as db:
            saved = _lookup(db, request)
            record = _accepted(saved.context, saved.completion)
            if record is None or not _matches(ack, _archive_ack(record)):
                raise WireError("expected an archive acknowledgement for this acceptance")
            changed = db.execute(
                "UPDATE archive_queue SET confirmed=1 WHERE request=? AND confirmed=0", (request,)
            )
            if (
                not changed.rowcount
                and not db.execute(
                    "SELECT 1 FROM archive_queue WHERE request=? AND confirmed=1", (request,)
                ).fetchone()
            ):
                raise WireError("missing archive queue record")
            return {"request": request, "outcome": "confirmed" if changed.rowcount else "duplicate"}
