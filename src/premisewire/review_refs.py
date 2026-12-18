"""Carry references through an untrusted draft. Only the receiving host chooses the cells."""

from base64 import urlsafe_b64encode
from hashlib import sha256

from .model import WireError
from .protocol import _hash, canonical
from .recheck import MAX_REVIEWS, _name
from .review_direction import review_destination
from .review_tool import _ReviewQueue

MAX_DRAFT = 32768
MAX_SLOTS = MAX_REVIEWS * 2


def _selection(slots: list[dict]) -> tuple[tuple[str, str], ...]:
    if type(slots) is not list or not 1 <= len(slots) <= MAX_SLOTS:
        raise WireError(f"expected 1 to {MAX_SLOTS} review slots")
    selected = []
    for item in slots:
        if type(item) is not dict or item.keys() != {"id", "field"}:
            raise WireError("expected a note ID and field")
        field = item["field"]
        if type(field) is not str or field not in ("status", "receipt_current"):
            raise WireError("expected status or receipt_current")
        selected.append((_name(item["id"]), field))
    if len(set(selected)) != len(selected):
        raise WireError("duplicate review slot")
    return tuple(selected)


def _token(context: str, value: dict) -> str:
    binding = canonical(["premisewire/review-ref/1", context, value])
    digest = sha256(binding.encode()).digest()
    return "r1." + urlsafe_b64encode(digest).decode("ascii").rstrip("=")


class _Report(_ReviewQueue):
    """Keep private host inputs fixed across an optional blocking draft read."""

    _canonical_pending = True

    def __init__(self, slots, **host):
        self._slots = _selection(slots)
        super().__init__(**host)

    def _values(self, packets: list[dict]) -> list[dict]:
        by_id = {p["id"]: row for p, row in zip(self._pending, packets, strict=True)}
        values = []
        for key, field in self._slots:
            if key not in by_id:
                raise WireError("no pending review for the selected note")
            packet = by_id[key]
            row = dict(id=key, attention=packet["attention"], cause=packet["cause"])
            values.append(review_destination(row, field))
        return values

    def issue(self) -> tuple[list[str], list[dict]]:
        packets = self._checked()
        values = self._values(packets)
        # Include the unselected tickets too. Replacing a neighboring note
        # changes the queue even if all requested values are still identical.
        context = _hash(
            [
                "premisewire/review-queue/1",
                self._host["case_id"],
                self._host["expected"],
                self._reviewer,
                self._pending,
                packets,
            ]
        )
        return [_token(context, value) for value in values], values

    def resolve(self, draft: str | bytes) -> list[dict]:
        if type(draft) not in (bytes, str) or len(draft) > MAX_DRAFT:
            raise WireError(f"expected a reference draft up to {MAX_DRAFT} bytes")
        try:
            data = draft.encode("ascii") if isinstance(draft, str) else draft
        except UnicodeError:
            raise WireError("expected an ASCII reference draft") from None
        refs, values = self.issue()
        # Never use an incoming reference as a selector. The one exact
        # allowed draft is known from the receiver's freshly checked inputs.
        if data.removesuffix(b"\n") != canonical(refs).encode():
            raise WireError("review references do not match the current selection")
        return values


def review_refs(slots: list[dict], **host) -> list[str]:
    """Issue one portable reference per selected field from a verified pending queue."""
    refs, _ = _Report(slots, **host).issue()
    return refs


def resolve_review_refs(draft: str | bytes, slots: list[dict], **host) -> list[dict]:
    """Recheck all tickets and resolve a canonical reference array, or return no cells."""
    return _Report(slots, **host).resolve(draft)


def review_values(slots: list[dict], **host) -> list[dict]:
    """Fill a fixed host template directly when no draft needs to cross a boundary."""
    report = _Report(slots, **host)
    return report._values(report._checked())
