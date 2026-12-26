"""Offer a read-only choice between a writer's active claims and check a reply."""

import re
from collections import Counter

from .build_refresh import _digest
from .correction_target import _inputs, _Latest
from .journal import Journal
from .model import WireError
from .protocol import MAX_EVENTS, _hash, canonical, decode

_MENU = "premisewire/correction-choices/1"
_REPLY = "premisewire/correction-choice/1"
_IGNORE = frozenset(
    "a an the my our your is was to in of on for at it i me we please correct correction "
    "change fix update revise result report claim statement entry job".split()
)


def _terms(text):
    return {word.lower() for word in re.findall("[A-Za-z0-9]+", text)} - _IGNORE


def _shortlist(events, request):
    # Only request terms can score. A rare shared word contributes more than
    # one repeated across several eligible claims. Count each once per claim.
    wanted = _terms(request)
    shared = [wanted & _terms(e.value + " " + e.evidence) for e in events]
    counts = Counter(term for overlap in shared for term in overlap)

    def rank(i):
        return sum(len(events) + 1 - counts[term] for term in shared[i]), events[i].seq

    return [events[i] for i in sorted(range(len(events)), key=rank, reverse=True)[:2]]


def _sample(latest, pin, writer):
    try:
        state = latest()
    except Exception:
        raise WireError("display permission unavailable") from None
    if type(state) is not dict or len(state) != 4 or any(type(k) is not str for k in state):
        raise WireError("expected a current display grant")
    generation = state.get("generation")
    if (
        type(generation) is not int
        or not 1 <= generation <= 2147483647
        or type(state.get("scope")) is not str
        or state["scope"] != "correction-choices"
        or type(state.get("pin")) is not str
        or state["pin"] != pin
        or type(state.get("writer")) is not str
        or state["writer"] != writer
    ):
        raise WireError("expected a current display grant")
    return generation


def _validate(journal, request, writer, view, latest):
    _inputs(journal, request, None, writer, latest)
    if type(view) is not str or view not in ("short", "all"):
        raise WireError("expected short or all")


def _current(journal, request, writer, view, latest):
    pin = journal.pin
    generation = _sample(latest, pin, writer)
    events = [
        e
        for e in journal.events
        if e.agent == writer and e.kind == "assert" and e.id not in journal._log.retired
    ]
    shown = _shortlist(events, request) if view == "short" else events
    menu = dict(
        format=_MENU,
        context=_hash([pin, writer, generation, request]),
        view=view,
        choices=[e.id for e in shown],
        more=len(shown) < len(events),
    )
    if _sample(latest, pin, writer) != generation or journal.pin != pin:
        raise WireError("display permission changed during review")
    return menu


def _local_id(value, writer):
    if type(value) is not str or not value.startswith(writer + ":"):
        return False
    seq = value[len(writer) + 1 :]
    return bool(re.fullmatch("[1-9][0-9]{0,3}", seq)) and int(seq) <= MAX_EVENTS


def _read(data, writer, view):
    if type(data) is not bytes or not 0 < len(data) <= 131072:
        raise WireError("expected at most 128 KiB of correction choices")
    menu = decode(data)
    if (
        type(menu) is not dict
        or menu.keys() != {"format", "context", "view", "choices", "more"}
        or menu["format"] != _MENU
        or not _digest(menu["context"])
        or menu["view"] != view
        or type(menu["more"]) is not bool
        or type(menu["choices"]) is not list
        or len(menu["choices"]) > (2 if view == "short" else MAX_EVENTS)
        or (menu["more"] and (view != "short" or len(menu["choices"]) != 2))
        or not all(_local_id(item, writer) for item in menu["choices"])
        or len(set(menu["choices"])) != len(menu["choices"])
        or canonical(menu).encode() != data
    ):
        raise WireError("expected canonical correction choices")
    return menu


def _recheck(saved, journal, request, writer, view, latest):
    current = _current(journal, request, writer, view, latest)
    if current != saved:
        raise WireError("correction choices no longer match")
    return current


def _reply(menu, selection):
    if selection is not None and (
        type(selection) is not str
        or not (selection in menu["choices"] or (selection == "all" and menu["more"]))
    ):
        raise WireError("expected a displayed correction choice")
    return dict(format=_REPLY, menu=_hash(menu), selection=selection)


def correction_choices(
    journal: Journal, request: str, *, writer: str, view: str, latest: _Latest
) -> dict:
    """Offer up to two ranked IDs or every eligible ID under a live display grant."""
    _validate(journal, request, writer, view, latest)
    return _current(journal, request, writer, view, latest)


def verify_correction_choices(
    menu_bytes: bytes, journal: Journal, request: str, *, writer: str, view: str, latest: _Latest
) -> dict:
    """Recompute a private menu from independent inputs before displaying local labels."""
    _validate(journal, request, writer, view, latest)
    saved = _read(menu_bytes, writer, view)
    return _recheck(saved, journal, request, writer, view, latest)


def answer_correction_choices(
    menu_bytes: bytes,
    journal: Journal,
    request: str,
    selection: str | None,
    *,
    writer: str,
    view: str,
    latest: _Latest,
) -> dict:
    """Bind a displayed ID, an expansion request or explicit None to the checked menu."""
    _validate(journal, request, writer, view, latest)
    saved = _read(menu_bytes, writer, view)
    reply = _reply(saved, selection)
    _recheck(saved, journal, request, writer, view, latest)
    return reply


def verify_correction_choice(
    reply_bytes: bytes,
    menu_bytes: bytes,
    journal: Journal,
    request: str,
    selection: str | None,
    *,
    writer: str,
    view: str,
    latest: _Latest,
) -> dict:
    """Check the original selection and exact displayed menu. Never apply a correction."""
    _validate(journal, request, writer, view, latest)
    saved = _read(menu_bytes, writer, view)
    reply = _reply(saved, selection)
    if (
        type(reply_bytes) is not bytes
        or len(reply_bytes) > 512
        or canonical(reply).encode() != reply_bytes
    ):
        raise WireError("reply differs from the displayed menu or original selection")
    _recheck(saved, journal, request, writer, view, latest)
    return reply
