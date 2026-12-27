"""Expand an authenticated Show all request in place using two local journal views."""

from hashlib import sha256

from .correction_choices import (
    _local_id,
    _read,
    _validate,
    correction_choices,
    verify_correction_choice,
)
from .correction_target import _Latest
from .journal import Journal
from .model import WireError
from .protocol import MAX_EVENTS, canonical, decode

_DISPLAY = "premisewire/correction-expansion/1"
_REPLY = "premisewire/expanded-choice/1"


def _packet(data, limit=512):
    if type(data) is not bytes or not 0 < len(data) <= limit:
        raise WireError("expected bounded correction bytes")


def _opening(menu_bytes, more_bytes, journal, request, writer, latest):
    _validate(journal, request, writer, "short", latest)
    _packet(menu_bytes)
    _packet(more_bytes)
    opening = _read(menu_bytes, writer, "short")
    if not opening["more"]:
        raise WireError("this menu cannot expand")
    return opening


def _expand(opening, menu_bytes, more_bytes, journal, request, writer, latest):
    verify_correction_choice(
        more_bytes, menu_bytes, journal, request, "all", writer=writer, view="short", latest=latest
    )
    full = correction_choices(journal, request, writer=writer, view="all", latest=latest)
    # Both reads can independently succeed if the host renews the grant between them.
    if opening["context"] != full["context"]:
        raise WireError("display permission changed between correction views")
    first = opening["choices"]
    order = first + [key for key in full["choices"] if key not in first]
    return dict(format=_DISPLAY, parent=sha256(more_bytes).hexdigest(), choices=order)


def expand_correction_choices(
    menu_bytes: bytes,
    more_bytes: bytes,
    journal: Journal,
    request: str,
    *,
    writer: str,
    latest: _Latest,
) -> dict:
    """Keep the first two rows and append the rest locally after checking Show all."""
    opening = _opening(menu_bytes, more_bytes, journal, request, writer, latest)
    return _expand(opening, menu_bytes, more_bytes, journal, request, writer, latest)


def _answer(display_bytes, opening, more_bytes, writer, selection):
    _packet(display_bytes, 131072)
    display = decode(display_bytes)
    choices = display.get("choices") if type(display) is dict else None
    if (
        type(choices) is not list
        or not 3 <= len(choices) <= MAX_EVENTS
        or choices[:2] != opening["choices"]
        or not all(_local_id(item, writer) for item in choices)
        or len(set(choices)) != len(choices)
        or choices[2:] != sorted(choices[2:], key=lambda item: int(item[len(writer) + 1 :]))
        or display_bytes
        != canonical(
            dict(format=_DISPLAY, parent=sha256(more_bytes).hexdigest(), choices=choices)
        ).encode()
    ):
        raise WireError("expected the retained correction display")
    if selection is not None and (type(selection) is not str or selection not in choices):
        raise WireError("expected a displayed assertion ID or null")
    return dict(format=_REPLY, display=sha256(display_bytes).hexdigest(), selection=selection)


def _checked(
    display_bytes,
    menu_bytes,
    more_bytes,
    journal,
    request,
    selection,
    writer,
    latest,
    reply_bytes=None,
):
    opening = _opening(menu_bytes, more_bytes, journal, request, writer, latest)
    reply = _answer(display_bytes, opening, more_bytes, writer, selection)
    if reply_bytes is not None and canonical(reply).encode() != reply_bytes:
        raise WireError("reply differs from the retained display or original selection")
    current = _expand(opening, menu_bytes, more_bytes, journal, request, writer, latest)
    if canonical(current).encode() != display_bytes:
        raise WireError("expanded correction choices no longer match")
    return reply


def answer_expanded_choices(
    display_bytes: bytes,
    menu_bytes: bytes,
    more_bytes: bytes,
    journal: Journal,
    request: str,
    selection: str | None,
    *,
    writer: str,
    latest: _Latest,
) -> dict:
    """Bind an explicit selection to the exact expanded display. Never edit the journal."""
    return _checked(
        display_bytes, menu_bytes, more_bytes, journal, request, selection, writer, latest
    )


def verify_expanded_choice(
    reply_bytes: bytes,
    display_bytes: bytes,
    menu_bytes: bytes,
    more_bytes: bytes,
    journal: Journal,
    request: str,
    selection: str | None,
    *,
    writer: str,
    latest: _Latest,
) -> dict:
    """Replay the opening and expansion against the host's independently retained inputs."""
    _packet(reply_bytes)
    return _checked(
        display_bytes,
        menu_bytes,
        more_bytes,
        journal,
        request,
        selection,
        writer,
        latest,
        reply_bytes,
    )
