"""Open only complete, independently authorized sections of a correction dashboard."""

import inspect
from collections.abc import Callable

from .correction_edit import _generation
from .correction_group import (
    _fields,
    correction_group,
    refresh_correction_group,
    verify_correction_group,
)
from .correction_target import _Latest
from .journal import Journal, _check_pin
from .journal_store import JournalStore
from .model import WireError
from .prepared_correction import _Reader
from .protocol import _atom

_ERROR = "Current correction panel unavailable."
_Sections = tuple[tuple[str, ...], ...]
_Resolve = Callable[[str], _Reader]


def _require(ok):
    if not ok:
        raise WireError(_ERROR)


def _digest(value):
    _require(type(value) is str)
    _check_pin(value)
    return value


def _layout(sections):
    _require(type(sections) is tuple and 1 <= len(sections) <= 32)
    seen = set()
    for section in sections:
        _require(type(section) is tuple and 1 <= len(section) <= 32 - len(seen))
        for key in section:
            _require(_digest(key) not in seen)
            seen.add(key)


def _sync(result):
    if inspect.iscoroutine(result):
        result.close()
        raise WireError(_ERROR)
    return result


def _snapshot(state, receiver):
    # Copy only validated scalar values. A host may reuse its grant dictionary.
    _fields(state, {"scope", "receiver", "pin", "grants"})
    _require(type(state["scope"]) is str and state["scope"] == "correction-group")
    _require(type(state["receiver"]) is str and state["receiver"] == receiver)
    pin = _digest(state["pin"])
    grants = state["grants"]
    _require(type(grants) is list and 1 <= len(grants) <= 32)
    rows = []
    for row in grants:
        _fields(row, {"correction", "goal", "after", "generation"})
        _require(type(row["goal"]) is str)
        _atom(row["goal"])
        rows.append(
            (
                _digest(row["correction"]),
                row["goal"],
                _digest(row["after"]),
                _generation(row["generation"]),
            )
        )
    return pin, tuple(rows)


def _panel(sections, latest, resolve, *, current=None, store=None, fetch=None, packet=None):
    try:
        _layout(sections)
        _require(callable(resolve))
        receiver = current.receiver if store is None else store._empty.receiver
        decision = _snapshot(_sync(latest()), receiver)
        pin, rows = decision
        _require(current is None or current.pin == pin)

        # Compare the entire ordered selection before touching any approval.
        # Taking any member of a section requires taking the whole section.
        keys = tuple(row[0] for row in rows)
        selected = set(keys)
        expected = tuple(k for section in sections if section[0] in selected for k in section)
        _require(keys == expected)

        def unchanged():
            state = _sync(latest())
            _require(_snapshot(state, receiver) == decision)
            return state

        readers = tuple(_sync(resolve(key)) for key in keys)
        # The strict group binds the resolved readers to these exact edits and
        # rechecks after resolution, before saving a delivery and before returning.
        if store is not None:
            return refresh_correction_group(readers, store, latest=unchanged, fetch=fetch)
        if packet is not None:
            return verify_correction_group(packet, readers, current, latest=unchanged)
        return correction_group(readers, current, latest=unchanged)
    except Exception:
        # Do not reveal which access check, section or approval was unavailable.
        pass
    raise WireError(_ERROR)


def correction_panel(
    sections: _Sections, current: Journal, *, latest: _Latest, resolve: _Resolve
) -> dict:
    """Check exactly the complete sections selected by the host at this publication."""
    _require(type(current) is Journal)
    return _panel(sections, latest, resolve, current=current)


def refresh_correction_panel(
    sections: _Sections,
    store: JournalStore,
    *,
    latest: _Latest,
    resolve: _Resolve,
    fetch: Callable[[str, str], bytes],
) -> dict:
    """Recover a missed delivery once for all selected sections."""
    _require(type(store) is JournalStore and callable(fetch))
    return _panel(sections, latest, resolve, store=store, fetch=fetch)


def verify_correction_panel(
    packet: bytes,
    sections: _Sections,
    current: Journal,
    *,
    latest: _Latest,
    resolve: _Resolve,
) -> dict:
    """Verify ordinary group bytes using the recipient's own layout and live decision."""
    _require(type(packet) is bytes and 1 <= len(packet) <= 32768 and type(current) is Journal)
    return _panel(sections, latest, resolve, current=current, packet=packet)
