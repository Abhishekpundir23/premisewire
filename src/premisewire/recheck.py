"""Read-only guidance for previously confirmed notes. Never issue a new answer."""

from collections.abc import Callable
from dataclasses import dataclass

from .challenge import _pin
from .model import WireError
from .observer import MAX_SAMPLES, _checked, _digest, _Message
from .protocol import NAME, _hash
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


def _gate(select: str, grant: str, confirmed: str | None) -> dict | None:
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
    return None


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
    held = _gate(select, grant, confirmed)
    if held is not None:
        return held
    return _Comparison(revision, original, prefix, baseline, select)


_UPDATE_KEYS = _NOTE_KEYS | {"instance", "seen"}
_CHECKPOINT_KEYS = {"grant", "confirmed", "revision", "digest", "tag"}


@dataclass(frozen=True)
class _Display:
    """Trusted host display state. The tag detects a record attached to a different note."""

    identity: tuple
    grant: str
    confirmed: str | None
    seen: dict | None

    def checkpoint(self, revision: int | None, digest: str | None) -> dict:
        tag = _hash([*self.identity, self.grant, self.confirmed, revision, digest])
        return dict(
            grant=self.grant, confirmed=self.confirmed, revision=revision, digest=digest, tag=tag
        )

    def result(self, decision: dict, checkpoint: dict, advanced: bool) -> dict:
        prior = self.seen
        if decision["action"] == "retain":
            attention = "clear"
        elif (
            prior is None
            or self.grant != prior["grant"]
            or self.confirmed != prior["confirmed"]
            or advanced
        ):
            attention = "new"
        else:
            attention = "open"
        return dict(**decision, attention=attention, checkpoint=checkpoint)


def _display(key: str, instance: str, options: dict, seen: dict | None) -> _Display:
    if type(instance) is not str or not NAME.fullmatch(instance):
        raise WireError("expected a note instance ID")
    opening = options["opening"].copy()
    identity = (
        "premisewire/review-display/1",
        key,
        instance,
        opening,
        options["baseline"],
        options["select"],
    )
    if seen is not None:
        if type(seen) is not dict or set(seen) != _CHECKPOINT_KEYS:
            raise WireError("expected the previous display checkpoint or null")
        seen = seen.copy()
        grant, confirmed = seen["grant"], seen["confirmed"]
        held = _gate(options["select"], grant, confirmed)
        revision, digest = seen["revision"], seen["digest"]
        if held is None:
            if not opening["revision"] <= _revision(revision) <= MAX_SAMPLES:
                raise WireError("display revision outside the review window")
            _pin(digest)
        elif revision is not None or digest is not None:
            raise WireError("withheld display checkpoint cannot include a history position")
        prior = _Display(identity, grant, confirmed, None)
        if _pin(seen["tag"]) != prior.checkpoint(revision, digest)["tag"]:
            raise WireError("display checkpoint does not match this note")
    return _Display(identity, options["grant"], options["confirmed"], seen)


def _name(value: str) -> str:
    if type(value) is not str or not NAME.fullmatch(value):
        raise WireError("expected a lowercase reviewer, note or instance ID")
    return value


def _versioned_note(case_id: str, note: dict) -> tuple[dict, _Comparison | dict]:
    if type(note) is not dict or set(note) != _NOTE_KEYS | {"instance", "version"}:
        raise WireError("invalid display note fields")
    options = note.copy()
    key = _name(options.pop("id"))
    instance = _name(options.pop("instance"))
    version = _revision(options.pop("version"))
    request = _prepare(case_id, **options)
    options["opening"] = options["opening"].copy()
    return dict(id=key, instance=instance, version=version, **options), request


def _display_for(note: dict, seen: dict | None) -> _Display:
    options = {k: note[k] for k in _NOTE_KEYS if k != "id"}
    return _display(note["id"], note["instance"], options, seen)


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

    def _prefix(self, revision: int, digest: str) -> None:
        if revision > len(self.pins):
            raise WireError("history is not a prefix of the authorized target")
        if revision not in self.prefixes:
            self.prefixes[revision] = _digest(self.case_id, self.pins[:revision])
        if self.prefixes[revision] != digest:
            raise WireError("history is not a prefix of the authorized target")

    def value(self, note: _Comparison, sample: dict, field: str) -> str | bool:
        if field == "status":
            return sample["status"]
        # A later display never replaces the question's original receipt.
        baseline = self.first_seen[note.baseline]
        return self.samples[baseline - 1]["receipt"] == sample["receipt"]

    def _changes(self, note: _Comparison, start: int) -> list[str] | None:
        """Selected changes since a revision, or None for a gap in the interval."""
        if start == len(self.pins):
            return []
        window = self.samples[start - 1 :]
        if None in window:
            return None
        changed = []
        for field in _FIELDS[note.select]:
            initial = self.value(note, window[0], field)
            if any(self.value(note, step, field) != initial for step in window[1:]):
                changed.append(field)
        return changed

    def compare(self, note: _Comparison, display: _Display | None = None) -> dict:
        self._prefix(note.revision, note.prefix)
        if self.pins[note.revision - 1] != note.original:
            raise WireError("the reviewed history is not a prefix of the authorized target")
        baseline = self.first_seen.get(note.baseline)
        if baseline is None or baseline > note.revision:
            raise WireError("original baseline missing from opening history")
        changed = self._changes(note, note.revision)
        if self.samples[-1] is None:
            decision = dict(action="wait", reason="unavailable", changed=[])
        elif changed is None:
            decision = dict(action="ask", reason="interrupted", changed=[])
        elif changed:
            decision = dict(action="ask", reason="changed", changed=changed)
        else:
            decision = dict(action="retain", reason="unchanged", changed=[])

        if display is None:
            return decision
        prior = display.seen
        advanced = False
        if prior is not None and prior["revision"] is not None:
            self._prefix(prior["revision"], prior["digest"])
            # Crossing either side of a gap requires attention even with identical endpoints.
            recent = self._changes(note, prior["revision"])
            advanced = recent is None or bool(recent)
        revision = len(self.pins)
        return display.result(
            decision, display.checkpoint(revision, self.prefixes[revision]), advanced
        )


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
    load: Callable[[], _Message],
    *,
    case_id: str,
    expected: str,
    notes: list[dict],
    updates: bool = False,
) -> list[dict]:
    _case(case_id)
    _pin(expected)
    if type(notes) is not list or not 1 <= len(notes) <= MAX_REVIEWS:
        raise WireError(f"expected 1 to {MAX_REVIEWS} review notes")

    # Validate every host record before invoking even a lazy file reader. Each
    # gated record is already a complete decision and never enters compare().
    keys = _UPDATE_KEYS if updates else _NOTE_KEYS
    requests = {}
    for position, note in enumerate(notes, 1):
        if type(note) is not dict or set(note) != keys:
            raise WireError(f"invalid fields in review note {position}")
        options = note.copy()
        key = options.pop("id")
        if type(key) is not str or not NAME.fullmatch(key):
            raise WireError(f"invalid ID in review note {position}")
        if key in requests:
            raise WireError(f"duplicate review note ID {key}")
        try:
            if updates:
                instance, seen = options.pop("instance"), options.pop("seen")
            request = _prepare(case_id, **options)
            display = _display(key, instance, options, seen) if updates else None
            requests[key] = (request, display)
        except WireError as exc:
            raise WireError(f"review note {key}: {exc}") from exc

    history = None
    decisions = []
    for key, (request, display) in requests.items():
        if isinstance(request, _Comparison):
            if history is None:
                history = _History(load(), case_id, expected)
            try:
                request = history.compare(request, display)
            except WireError as exc:
                raise WireError(f"review note {key}: {exc}") from exc
        elif display is not None:
            request = display.result(request, display.checkpoint(None, None), False)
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


def review_updates(feed: _Message, *, case_id: str, expected: str, notes: list[dict]) -> list[dict]:
    """Mark each unresolved item new or open relative to its last trusted display.

    Supply the batch note plus an instance ID and seen (None on first display).
    Save a returned checkpoint privately only after showing that row. The tag
    binds it to the note and does not authenticate the host or prove delivery.
    A withheld comparison cannot checkpoint any evidence. No state is written.
    """
    return _batch(lambda: feed, case_id=case_id, expected=expected, notes=notes, updates=True)
