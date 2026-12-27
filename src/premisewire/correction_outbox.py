"""Retain authenticated correction deliveries locally until durable confirmation."""

import inspect
import os
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import current_thread
from time import monotonic_ns

from .correction_receiver import CorrectionReceiver, CorrectionTicket
from .correction_submission import read_correction_submission
from .model import WireError
from .protocol import NAME, decode

_APPLICATION = 0x5057434F  # PWCO
_ERROR = "correction outbox unavailable"
_Authorize = Callable[[str, str, bytes], bool]


@dataclass(frozen=True, slots=True)
class CorrectionDelivery:
    """Local state without the private submission bytes."""

    caller: str
    action: str
    status: str


@dataclass(frozen=True, slots=True)
class CorrectionUpdate(CorrectionDelivery):
    """One attempt or completion. Only confirmation carries a verified receipt."""

    receipt: dict | None = None
    admitted_ns: int | None = None
    finished_ns: int | None = None


def _key(caller, action):
    if any(type(s) is not str or not NAME.fullmatch(s) for s in (caller, action)):
        raise WireError("expected caller and action identifiers")
    return caller, action


def _check(packet):
    if type(packet) is not bytes or not 1 <= len(packet) <= 1024:
        raise WireError("expected at most 1024 bytes of correction submission")
    obj = decode(packet)
    if type(obj) is not dict:
        raise WireError("expected a correction submission")
    read_correction_submission(packet, conversation=obj.get("conversation"), stage=obj.get("stage"))


def _options(authorize, policy):
    if type(policy) is not str or policy not in ("immediate", "backoff", "fair"):
        raise WireError("unknown correction retry policy")
    if not callable(authorize) or any(
        check(fn)
        for fn in (authorize, authorize.__call__)
        for check in (
            inspect.iscoroutinefunction,
            inspect.isgeneratorfunction,
            inspect.isasyncgenfunction,
        )
    ):
        raise WireError("expected a synchronous delivery authorizer")


def _open(path, capacity=None):
    if not isinstance(path, (str, Path)) or str(path) in ("", ":memory:"):
        raise WireError("expected a persistent correction outbox path")
    db = None
    try:
        path = Path(path).absolute()
        if capacity is not None:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        if not path.is_file():
            raise WireError(_ERROR)
        identity = path.stat()
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)
        db.execute("PRAGMA synchronous=FULL")
        # Keep the file locked across commits. A second sender must never treat a
        # live ticket as an abandoned attempt and release it for recovery.
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        with db:
            db.execute("BEGIN EXCLUSIVE")
            if capacity is not None:
                db.execute(f"PRAGMA application_id={_APPLICATION}")
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE settings (capacity INTEGER NOT NULL)")
                db.execute("INSERT INTO settings VALUES (?)", (capacity,))
                db.execute("""CREATE TABLE outbox (
                    id INTEGER PRIMARY KEY, caller TEXT NOT NULL, action TEXT NOT NULL,
                    packet BLOB NOT NULL, status TEXT NOT NULL
                    CHECK(status IN ('ready','uncertain','denied')),
                    UNIQUE(caller, action))""")
            if db.execute("PRAGMA application_id").fetchone() != (_APPLICATION,) or db.execute(
                "PRAGMA user_version"
            ).fetchone() != (1,):
                raise WireError(_ERROR)
            settings = db.execute("SELECT capacity FROM settings").fetchmany(2)
            if len(settings) != 1:
                raise WireError(_ERROR)
            limit = settings[0][0]
            count = db.execute("SELECT count(*) FROM outbox").fetchone()[0]
            if type(limit) is not int or not 1 <= limit <= 65536 or count > limit:
                raise WireError(_ERROR)
            for caller, action, packet, status in db.execute(
                "SELECT caller, action, packet, status FROM outbox"
            ):
                _key(caller, action)
                _check(packet)
                if status not in ("ready", "uncertain", "denied"):
                    raise WireError(_ERROR)
        if not os.path.samestat(identity, path.stat()):
            raise WireError(_ERROR)
        return db, limit, path, identity
    except (OSError, ValueError, sqlite3.Error, WireError):
        if db is not None:
            db.close()
        raise WireError(_ERROR) from None


class CorrectionOutbox:
    """A single-owner SQLite sender. Drive pump() regularly from the owning thread.

    The host must preserve the exact caller, action, packet and review database
    binding across restarts. Only explicit capacity refusals retry automatically.
    """

    @classmethod
    def create(
        cls, path: str | Path, authorize: _Authorize, *, capacity: int = 64, policy: str = "fair"
    ) -> "CorrectionOutbox":
        """Create an exclusive private file. Never initialize over existing work."""
        if type(capacity) is not int or not 1 <= capacity <= 65536:
            raise WireError("expected capacity between 1 and 65536")
        _options(authorize, policy)
        box = cls.__new__(cls)
        box._start(_open(path, capacity), authorize, policy)
        return box

    def __init__(self, path: str | Path, authorize: _Authorize, *, policy: str = "fair"):
        """Reopen a saved outbox. Previously active deliveries remain uncertain."""
        _options(authorize, policy)
        self._start(_open(path), authorize, policy)

    def _start(self, storage, authorize, policy):
        self._db, self._capacity, self._path, self._identity = storage
        self._authorize = authorize
        self._policy = policy
        self._process = os.getpid()
        self._owner = current_thread()
        self._active = False
        self._tickets: dict[tuple[str, str], CorrectionTicket] = {}
        self._retry: dict[tuple[str, str], tuple[int, int]] = {}
        self._order: dict[str, None] = {}

    def _check_file(self):
        if not os.path.samestat(self._identity, self._path.stat()):
            raise WireError(_ERROR)

    @contextmanager
    def _access(self, *, check_file=True):
        if (
            self._db is None
            or self._process != os.getpid()
            or current_thread() is not self._owner
            or self._active
        ):
            raise WireError(_ERROR)
        self._active = True
        try:
            if check_file:
                self._check_file()
            yield self._db
            if check_file:
                self._check_file()
        except (OSError, sqlite3.Error):
            raise WireError(_ERROR) from None
        finally:
            self._active = False

    def enqueue(self, packet: bytes, *, caller: str, action: str) -> bool:
        """Persist a new action or return False if full. Authentication belongs to the host."""
        key = _key(caller, action)
        _check(packet)
        with self._access() as db, db:
            if db.execute("SELECT 1 FROM outbox WHERE caller=? AND action=?", key).fetchone():
                raise WireError("delivery already retained")
            if db.execute("SELECT count(*) FROM outbox").fetchone()[0] >= self._capacity:
                return False
            db.execute(
                "INSERT INTO outbox(caller,action,packet,status) VALUES(?,?,?,'ready')",
                (*key, packet),
            )
        return True

    @property
    def pending(self) -> int:
        """All retained deliveries including those awaiting manual review."""
        with self._access() as db:
            return db.execute("SELECT count(*) FROM outbox").fetchone()[0]

    def items(self) -> tuple[CorrectionDelivery, ...]:
        """Inspect retained work in insertion order."""
        with self._access() as db:
            return tuple(
                CorrectionDelivery(c, a, "pending" if (c, a) in self._tickets else status)
                for c, a, status in db.execute(
                    "SELECT caller,action,status FROM outbox ORDER BY id"
                )
            )

    def _change(self, key, status, expected):
        with self._db as db:
            changed = db.execute(
                "UPDATE outbox SET status=? WHERE caller=? AND action=? AND status=?",
                (status, *key, expected),
            )
            if changed.rowcount != 1:
                raise WireError("unexpected delivery status")

    def recover(self, *, caller: str, action: str) -> None:
        """After reconciliation, allow a fresh attempt with the identical saved delivery."""
        key = _key(caller, action)
        with self._access():
            if key in self._tickets:
                raise WireError("delivery still pending")
            self._change(key, "ready", "uncertain")

    def discard(self, *, caller: str, action: str) -> None:
        """Release a denied or uncertain row after host review. This cannot cancel work."""
        key = _key(caller, action)
        with self._access() as db, db:
            if (
                key in self._tickets
                or not db.execute(
                    "DELETE FROM outbox WHERE caller=? AND action=? AND status IN ('uncertain','denied')",
                    key,
                ).rowcount
            ):
                raise WireError("expected a denied or uncertain delivery")

    def _collect(self):
        for key, ticket in self._tickets.items():
            if not ticket.done():
                continue
            try:
                receipt = ticket.result(0)
            except WireError:
                update = CorrectionUpdate(*key, "uncertain")
            else:
                update = CorrectionUpdate(
                    *key, "confirmed", receipt, ticket.admitted_ns, ticket.finished_ns
                )
            yield update

    def _acknowledge(self, completed):
        # If any attempt or deletion fails, retain every completed ticket and
        # all its saved rows so the next pump can collect them again.
        keys = [(u.caller, u.action) for u in completed if u.status == "confirmed"]
        if keys:
            with self._db as db:
                changed = db.executemany(
                    "DELETE FROM outbox WHERE caller=? AND action=? AND status='uncertain'", keys
                )
                if changed.rowcount != len(keys):
                    raise WireError(_ERROR)
        for update in completed:
            del self._tickets[update.caller, update.action]

    def _eligible(self, completed):
        ready = self._db.execute(
            "SELECT caller,action FROM outbox WHERE status='ready' ORDER BY id"
        ).fetchall()
        if self._policy != "fair":
            return ready
        # Keep successful callers behind callers that couldn't obtain a slot.
        first = {}
        for caller, action in ready:
            first.setdefault(caller, action)
        self._order = {c: None for c in self._order if c in first}
        self._order.update(dict.fromkeys(first))
        done = {(u.caller, u.action) for u in completed}
        active = {c for c, _ in self._tickets.keys() - done}
        return [(c, first[c]) for c in self._order if c not in active]

    def _allowed(self, key, packet):
        try:
            decision = self._authorize(*key, packet)
            if inspect.iscoroutine(decision):
                decision.close()
            return decision is True
        except Exception:
            return False

    def _send(self, key, receiver):
        packet = self._db.execute(
            "SELECT packet FROM outbox WHERE caller=? AND action=?", key
        ).fetchone()[0]
        # Write before crossing either application boundary. A crash anywhere
        # from authorization through receipt collection requires reconciliation.
        self._change(key, "uncertain", "ready")
        delay, _ = self._retry.pop(key, (0, 0))
        if not self._allowed(key, packet):
            self._change(key, "denied", "uncertain")
            return "denied"
        self._check_file()
        caller, action = key
        try:
            ticket = receiver.offer(packet, caller=caller, action=action)
        except Exception:
            return "uncertain"
        if ticket is None:
            self._change(key, "ready", "uncertain")
            if self._policy != "immediate":
                delay = min(16_000_000, max(1_000_000, delay * 2))
                self._retry[key] = (delay, monotonic_ns() + delay)
            return "busy"
        self._tickets[key] = ticket
        if self._policy == "fair":
            del self._order[caller]
            self._order[caller] = None
        return "pending"

    def pump(self, receiver: CorrectionReceiver) -> tuple[CorrectionUpdate, ...]:
        """Collect completed tickets and attempt eligible deliveries once. Never wait for space."""
        if type(receiver) is not CorrectionReceiver:
            raise WireError("expected a correction receiver")
        with self._access():
            completed = list(self._collect())
            updates = completed.copy()
            blocked = set()
            for key in self._eligible(completed):
                caller, _ = key
                if caller in blocked or monotonic_ns() < self._retry.get(key, (0, 0))[1]:
                    blocked.add(caller)
                    continue
                status = self._send(key, receiver)
                updates.append(CorrectionUpdate(*key, status))
                if status == "busy":
                    blocked.add(caller)
            self._acknowledge(completed)
            return tuple(updates)

    def close(self) -> None:
        """Release the file and forget ticket handles. The receiver drains separately."""
        if self._db is not None:
            with self._access(check_file=False) as db:
                db.close()
                self._db = None
                self._tickets.clear()

    def __enter__(self):
        with self._access():
            return self

    def __exit__(self, *exc):
        self.close()
