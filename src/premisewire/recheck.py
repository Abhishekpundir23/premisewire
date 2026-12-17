"""Read-only guidance for previously confirmed notes. Never issue a new answer."""

from collections.abc import Callable
from dataclasses import dataclass

from .challenge import _pin
from .model import WireError
from .observer import MAX_SAMPLES, _checked, _digest, _Message
from .protocol import NAME
from .scope import _FIELDS, GRANTS
from .tracked import _case, _revision

MAX_REVIEWS = 256
_NOTE_KEYS = {"id", "opening", "baseline", "select", "grant", "confirmed"}


@dataclass(frozen=True)
class _Comparison:
    """Immutable copy of an eligible request, captured before loading the evidence."""

    revision: int
    original: str
    prefix: str
    baseline: str
    select: str


def _prepare(
    case_id: str,
    *,
    opening: dict,
    baseline: str,
    select: str,
    grant: str,
    confirmed: str | None,
) -> _Comparison | dict:
    _pin(baseline)
    if type(opening) is not dict or set(opening) != {"case", "revision", "digest", "fingerprint"}:
        raise WireError("expected the original observer head")
    revision = _revision(opening["revision"])
    if _case(opening["case"]) != case_id or revision > MAX_SAMPLES:
        raise WireError("invalid opening case or revision")
    original = _pin(opening["fingerprint"])
    prefix = _pin(opening["digest"])
    if type(select) is not str or select not in _FIELDS:
        raise WireError("expected the original selection")
    if type(grant) is not str or grant not in GRANTS:
        raise WireError("expected an independent grant for this review")
    if confirmed is not None and (type(confirmed) is not str or confirmed not in _FIELDS):
        raise WireError("expected a confirmed selection or None")

    if grant not in (select, "both"):
        return dict(action="deny", reason="denied", changed=[])
    if confirmed is None:
        return dict(action="ask", reason="unconfirmed", changed=[])
    if confirmed != select:
        return dict(action="ask", reason="mismatch", changed=[])
    return _Comparison(revision, original, prefix, baseline, select)


class _History:
    """One checked snapshot. Share only facts derived from that snapshot within this call."""

    def __init__(self, feed: _Message, case_id: str, expected: str):
        checked, self.pins = _checked(feed, authorized=(case_id, expected))
        self.case_id = case_id
        self.samples = checked["samples"]
        self.prefixes = {len(self.pins): expected}
        self.first_seen = {}
        for i, pin in enumerate(self.pins, 1):
            if pin is not None:
                self.first_seen.setdefault(pin, i)

    def compare(self, note: _Comparison) -> dict:
        revision = note.revision
        if revision > len(self.pins) or self.pins[revision - 1] != note.original:
            raise WireError("the reviewed history is not a prefix of the authorized target")
        if revision not in self.prefixes:
            self.prefixes[revision] = _digest(self.case_id, self.pins[:revision])
        if self.prefixes[revision] != note.prefix:
            raise WireError("the reviewed history is not a prefix of the authorized target")
        baseline = self.first_seen.get(note.baseline)
        if baseline is None or baseline > revision:
            raise WireError("original baseline missing from opening history")
        if self.samples[-1] is None:
            return dict(action="wait", reason="unavailable", changed=[])
        later = self.samples[revision:]
        if None in later:
            return dict(action="ask", reason="interrupted", changed=[])

        def value(sample: dict, field: str):
            if field == "status":
                return sample["status"]
            # Compare currency against the same receipt throughout the interval.
            return self.samples[baseline - 1]["receipt"] == sample["receipt"]

        changed = []
        for field in _FIELDS[note.select]:
            initial = value(self.samples[revision - 1], field)
            if any(value(step, field) != initial for step in later):
                changed.append(field)
        if changed:
            return dict(action="ask", reason="changed", changed=changed)
        return dict(action="retain", reason="unchanged", changed=[])


def _assess(load: Callable[[], _Message], *, case_id: str, expected: str, **options) -> dict:
    _case(case_id)
    _pin(expected)
    request = _prepare(case_id, **options)
    if isinstance(request, _Comparison):
        return _History(load(), case_id, expected).compare(request)
    return request


def assess_review(
    feed: _Message,
    *,
    case_id: str,
    expected: str,
    opening: dict,
    baseline: str,
    select: str,
    grant: str,
    confirmed: str | None,
) -> dict:
    """Check continuity of a previously confirmed field selection on a pinned run.

    Supply the trusted opening observer head, a separate current comparison
    grant and the caller's original selection (None if it cannot be confirmed).
    Bind the comparison to the original baseline fingerprint. Host guidance only.
    """
    return _assess(
        lambda: feed,
        case_id=case_id,
        expected=expected,
        opening=opening,
        baseline=baseline,
        select=select,
        grant=grant,
        confirmed=confirmed,
    )


def _batch(
    load: Callable[[], _Message], *, case_id: str, expected: str, notes: list[dict]
) -> list[dict]:
    _case(case_id)
    _pin(expected)
    if type(notes) is not list or not 1 <= len(notes) <= MAX_REVIEWS:
        raise WireError(f"expected 1 to {MAX_REVIEWS} review notes")

    # Validate every host record before invoking even a lazy file reader. Each
    # gated record is already a complete decision and never enters compare().
    requests = {}
    for position, note in enumerate(notes, 1):
        if type(note) is not dict or set(note) != _NOTE_KEYS:
            raise WireError(f"invalid fields in review note {position}")
        options = note.copy()
        key = options.pop("id")
        if type(key) is not str or not NAME.fullmatch(key):
            raise WireError(f"invalid ID in review note {position}")
        if key in requests:
            raise WireError(f"duplicate review note ID {key}")
        try:
            requests[key] = _prepare(case_id, **options)
        except WireError as exc:
            raise WireError(f"review note {key}: {exc}") from exc

    history = None
    decisions = []
    for key, request in requests.items():
        if isinstance(request, _Comparison):
            if history is None:
                history = _History(load(), case_id, expected)
            try:
                request = history.compare(request)
            except WireError as exc:
                raise WireError(f"review note {key}: {exc}") from exc
        decisions.append(dict(id=key, **request))
    return decisions


def assess_reviews(feed: _Message, *, case_id: str, expected: str, notes: list[dict]) -> list[dict]:
    """Check up to 256 trusted host records against one pinned history, in order.

    Each note supplies a unique id and its own opening, baseline, select, grant
    and confirmed choice. Never populate these from an untrusted delivery.
    Invalid metadata or failed verification rejects the entire call. If all
    notes lack permission or confirmation, the feed remains unread.
    """
    return _batch(lambda: feed, case_id=case_id, expected=expected, notes=notes)
