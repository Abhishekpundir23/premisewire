"""A checked review between independently provisioned desks.

Every live operation depends on an authenticated, synchronous producer call.
A receipt is historical. Neither the public identifier nor a nonce authenticates
a sender, ensures delivery of source updates, or authorizes access to fields.
"""

import re
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .challenge import _pin
from .model import WireError
from .protocol import _hash, canonical, decode
from .recheck import _name
from .review_desk import _pending_snapshot, _tickets
from .review_refs import _Report
from .tracked import TrackedTurnStore, _case

MAX_MESSAGE = 4096
_OFFER = "premisewire/review-offer/1"
_PROBE = "premisewire/review-probe/1"
_REPLY = "premisewire/review-confirmation/1"
_RECEIPT = "premisewire/review-received/1"
_WITHDRAWAL = "premisewire/review-withdrawal/1"
_WITHDRAWN = "premisewire/review-withdrawn/1"
_ERROR = "Review exchange unavailable."
_SCHEMA = """CREATE TABLE IF NOT EXISTS review_exchanges (
    request TEXT PRIMARY KEY NOT NULL,
    route TEXT NOT NULL,
    offer TEXT NOT NULL,
    local TEXT NOT NULL,
    binding TEXT NOT NULL
)"""
_WITHDRAWALS = """CREATE TABLE IF NOT EXISTS review_withdrawals (
    request TEXT NOT NULL,
    route TEXT NOT NULL,
    offer TEXT NOT NULL,
    PRIMARY KEY (request, route, offer)
)"""
Message = str | bytes | dict
Confirm = Callable[[dict], Message]


def _object(message: Message) -> dict:
    if type(message) is dict:
        # In-process objects must already have JSON shape. Do not coerce tuples
        # to arrays or numeric keys to strings when checking an artifact.
        def check(value, depth=0):
            if depth > 4:
                raise WireError(_ERROR)
            if type(value) is dict and len(value) <= 4:
                for k, v in value.items():
                    if type(k) is not str or len(k) > MAX_MESSAGE:
                        raise WireError(_ERROR)
                    check(v, depth + 1)
            elif type(value) is list and len(value) == 1:
                check(value[0], depth + 1)
            elif type(value) is not str or len(value) > MAX_MESSAGE:
                raise WireError(_ERROR)

        check(message)
        message = canonical(message)
    if type(message) not in (str, bytes) or len(message) > MAX_MESSAGE:
        raise WireError(_ERROR)
    try:
        raw = message.encode() if type(message) is str else message
        if len(raw) <= MAX_MESSAGE:
            obj = decode(raw)
            if type(obj) is dict:
                return obj
    except (WireError, UnicodeError):
        pass
    raise WireError(_ERROR)


def _offer(identifier: str, encoding: str) -> dict:
    offer = dict(format=_OFFER, id=identifier)
    if encoding == "json":
        return offer
    if encoding == "a2a":
        return dict(artifactId=identifier, parts=[dict(mediaType="application/json", data=offer)])
    raise WireError("expected json or a2a")


def _identifier(message, encoding):
    obj = _object(message)
    identifier = _pin(obj.get("artifactId" if encoding == "a2a" else "id"))
    if obj != _offer(identifier, encoding):
        raise WireError(_ERROR)
    return identifier


def withdraw_exchange_offer(message: Message, *, encoding="json") -> dict:
    """Producer. Retire an original offer on an authenticated control channel."""
    return dict(format=_WITHDRAWAL, id=_identifier(message, encoding))


def _receipt(identifier):
    return dict(format=_RECEIPT, id=identifier)


def verify_exchange_receipt(message: Message, receipt: Message, *, encoding="json") -> bool:
    """Match a trusted original offer to an acknowledgement from the authenticated peer."""
    if _object(receipt) != _receipt(_identifier(message, encoding)):
        raise WireError(_ERROR)
    return True


@dataclass(frozen=True)
class _Snapshot:
    review: str
    expected: str
    pending: list[dict]
    cells: list[dict]

    def source(self):
        return _hash(["premisewire/review-source/1", self.review, self.pending])

    def local(self):
        return _hash(["premisewire/review-recipient/1", self.review, self.pending])


def _binding(request, route, offer, local):
    return _hash(["premisewire/review-exchange/1", request, route, offer, local])


class ReviewExchange:
    """One trusted route and local desk. The host supplies all identities and files."""

    def __init__(self, database: str | Path, *, case_id, reviewer, sender, recipient, task):
        self._store = TrackedTurnStore(database)
        self._case = _case(case_id)
        self._reviewer = _name(reviewer)
        if (
            sender == recipient
            or type(task) is not str
            or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", task)
        ):
            raise WireError("expected distinct peers and a task ID")
        self._route = (_name(sender), _name(recipient), task)
        self._scope = _hash(
            ["premisewire/review-route/1", *self._route, self._case, self._reviewer]
        )

    def _snapshot(self, request, *, slots, expected, feed, pending, packets) -> _Snapshot:
        _name(request)
        try:
            report = _Report(
                slots,
                database=self._store._path,
                case_id=self._case,
                reviewer=self._reviewer,
                expected=expected,
                feed=feed,
                pending=pending,
                packets=packets,
            )
            verified = report._checked()
            cells = report._values(verified)
        except (OSError, WireError):
            raise WireError(_ERROR) from None
        # The two desks issue independent random tickets. Compare the complete
        # verified contexts and ordered fields while keeping those tickets local.
        review = _hash(
            [
                "premisewire/review-agreement/1",
                *self._route,
                request,
                self._case,
                self._reviewer,
                expected,
                [p["id"] for p in report._pending],
                verified,
                cells,
            ]
        )
        return _Snapshot(review, expected, report._pending, cells)

    def offer(self, request: str, *, encoding="json", **inputs) -> dict:
        """Producer. Issue an opaque offer for the host-selected fields."""
        return _offer(self._snapshot(request, **inputs).source(), encoding)

    def confirm(self, request: str, probe: Message, **inputs) -> dict:
        """Producer. Recompute the offer from current authority for this particular probe."""
        data = _object(probe)
        if set(data) != {"format", "id", "nonce"} or data["format"] != _PROBE:
            raise WireError(_ERROR)
        nonce, identifier = _pin(data["nonce"]), _pin(data["id"])
        current = self._snapshot(request, **inputs)
        if current.source() != identifier:
            raise WireError(_ERROR)
        return dict(format=_REPLY, id=identifier, nonce=nonce, review=current.review)

    @staticmethod
    def _confirm(identifier: str, current: _Snapshot, confirm: Confirm):
        if not callable(confirm):
            raise WireError(_ERROR)
        nonce = secrets.token_hex(32)
        try:
            reply = confirm(dict(format=_PROBE, id=identifier, nonce=nonce))
            if _object(reply) == dict(
                format=_REPLY, id=identifier, nonce=nonce, review=current.review
            ):
                return
        except (WireError, OSError, EOFError):
            pass
        raise WireError(_ERROR)

    def _lookup(self, db: sqlite3.Connection, request: str) -> tuple[str, str] | None:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_exchanges'"
        ).fetchone():
            return None
        row = db.execute(
            "SELECT route,offer,local,binding FROM review_exchanges WHERE request=?",
            (request,),
        ).fetchone()
        if row is None:
            return None
        route, offer, local, binding = row
        if route != self._scope or _binding(request, route, _pin(offer), _pin(local)) != binding:
            raise WireError(_ERROR)
        return offer, local

    def _active(self, db, request, identifier):
        if (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_withdrawals'"
            ).fetchone()
            and db.execute(
                "SELECT 1 FROM review_withdrawals WHERE request=? AND route=? AND offer=?",
                (request, self._scope, identifier),
            ).fetchone()
        ):
            raise WireError(_ERROR)

    def withdraw(self, request: str, notice: Message) -> dict:
        """Recipient. Remember an authenticated withdrawal even before first delivery."""
        _name(request)
        obj = _object(notice)
        identifier = _pin(obj.get("id"))
        if obj != dict(format=_WITHDRAWAL, id=identifier):
            raise WireError(_ERROR)
        with self._store._transaction() as db:
            db.execute(_WITHDRAWALS)
            db.execute(
                """INSERT INTO review_withdrawals(request,route,offer) VALUES (?,?,?)
                   ON CONFLICT(request,route,offer) DO NOTHING""",
                (request, self._scope, identifier),
            )
        return self._withdrawn(request, identifier)

    def _withdrawn(self, request, identifier):
        # A pre-arrival withdrawal has no stored offer to bind it to the route.
        # Echoing just the ID could falsely acknowledge a misrouted correction.
        binding = _hash([_WITHDRAWN, _name(request), self._scope, identifier])
        return dict(format=_WITHDRAWN, id=binding)

    def verify_withdrawal(
        self, request: str, message: Message, acknowledgement: Message, *, encoding="json"
    ) -> bool:
        """Producer. Match an authenticated acknowledgement to this exact route and offer."""
        if _object(acknowledgement) != self._withdrawn(request, _identifier(message, encoding)):
            raise WireError(_ERROR)
        return True

    @contextmanager
    def _recipient_snapshot(self):
        # A killed writer can leave a hot rollback journal. Only SQLite can
        # recover it. Retry opening the snapshot once, never the operation
        # itself or any confirmation callback.
        with ExitStack() as stack:
            try:
                db = stack.enter_context(self._store._transaction(read_only=True))
            except WireError as exc:
                code = getattr(exc.__cause__, "sqlite_errorcode", None)
                if code != sqlite3.SQLITE_READONLY_ROLLBACK:
                    raise
                with self._store._transaction():
                    pass
                db = stack.enter_context(self._store._transaction(read_only=True))
            yield db

    def _get(self, request):
        _name(request)
        with self._recipient_snapshot() as db:
            return self._lookup(db, request)

    def receipt(self, request: str) -> dict:
        """Recipient. Recover the committed arrival without a remote call."""
        saved = self._get(request)
        if saved is None:
            raise WireError(_ERROR)
        return _receipt(saved[0])

    def accept(
        self, request: str, message: Message, *, confirm: Confirm, encoding="json", **inputs
    ) -> dict:
        """Recipient. Insert one arrival or recover an exact earlier acceptance."""
        identifier = _identifier(message, encoding)
        _name(request)
        with self._recipient_snapshot() as db:
            saved = self._lookup(db, request)
            if saved is None:
                self._active(db, request, identifier)
        if saved is not None:
            if saved[0] != identifier:
                raise WireError(_ERROR)
            return _receipt(identifier)
        try:
            current = self._snapshot(request, **inputs)
            self._confirm(identifier, current, confirm)
        except WireError:
            # Another receiver may have committed while we waited for the producer.
            saved = self._get(request)
            if saved is not None and saved[0] == identifier:
                return _receipt(identifier)
            raise
        with self._store._transaction() as db:
            saved = self._lookup(db, request)
            if saved is not None:
                if saved[0] != identifier:
                    raise WireError(_ERROR)
                return _receipt(identifier)
            self._active(db, request, identifier)
            _pending_snapshot(db, self._case, current.expected, _tickets(current.pending))
            local = current.local()
            db.execute(_SCHEMA)
            db.execute(
                """INSERT INTO review_exchanges(request,route,offer,local,binding)
                   VALUES (?,?,?,?,?)""",
                (
                    request,
                    self._scope,
                    identifier,
                    local,
                    _binding(request, self._scope, identifier, local),
                ),
            )
        return _receipt(identifier)

    def read(self, request: str, *, confirm: Confirm, **inputs) -> list[dict]:
        """Recipient. Check both authorities again. Never release historical answers."""
        _name(request)
        with self._recipient_snapshot() as db:
            saved = self._lookup(db, request)
            if saved is None:
                raise WireError(_ERROR)
            self._active(db, request, saved[0])
        current = self._snapshot(request, **inputs)
        if current.local() != saved[1]:
            raise WireError(_ERROR)
        self._confirm(saved[0], current, confirm)
        with self._recipient_snapshot() as db:
            if self._lookup(db, request) != saved:
                raise WireError(_ERROR)
            self._active(db, request, saved[0])
            _pending_snapshot(db, self._case, current.expected, _tickets(current.pending))
        return current.cells
