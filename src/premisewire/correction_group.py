"""Check one ordered group of prepared corrections at a single publication."""

import inspect
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from .correction_edit import _generation
from .correction_target import _Latest
from .engine import _status
from .journal import Journal, _check_pin
from .journal_store import JournalStore
from .model import WireError
from .prepared_correction import _Reader
from .protocol import canonical

_ERROR = "Current correction group unavailable."
_FORMAT = "premisewire/correction-group/1"
_Readers = tuple[_Reader, ...]


def _require(allowed):
    if not allowed:
        raise WireError(_ERROR)


def _active(readers):
    for reader in readers:
        reader._check_owner()
        _require(reader._active)


@contextmanager
def _reserve(readers) -> Iterator[tuple]:
    _require(type(readers) is tuple and 1 <= len(readers) <= 32)
    _require(all(type(r) is _Reader and not r._busy for r in readers))
    _active(readers)
    changes = tuple(r._change for r in readers)
    _require(len({change.correction for change in changes}) == len(changes))
    for reader in readers:
        reader._busy = True
    try:
        yield changes
    finally:
        for reader in readers:
            reader._busy = False


def _fields(value, keys):
    _require(
        type(value) is dict
        and len(value) == len(keys)
        and all(type(k) is str for k in value)
        and value.keys() == keys
    )


def _sample(latest, receiver, changes, readers):
    # The host supplies one coherent snapshot of all selected grants and
    # the publication. Never retain a mutable host container across calls.
    state = latest()
    if inspect.iscoroutine(state):
        state.close()
    _active(readers)
    _fields(state, {"scope", "receiver", "pin", "grants"})
    _require(type(state["scope"]) is str and state["scope"] == "correction-group")
    _require(type(state["receiver"]) is str and state["receiver"] == receiver)
    pin = state["pin"]
    _require(type(pin) is str)
    _check_pin(pin)
    grants = state["grants"]
    _require(type(grants) is list and len(grants) == len(changes))
    generations = []
    for grant, change in zip(grants, changes, strict=True):
        _fields(grant, {"correction", "goal", "after", "generation"})
        for key in ("correction", "goal", "after"):
            _require(type(grant[key]) is str and grant[key] == getattr(change, key))
        generations.append(_generation(grant["generation"]))
    return pin, tuple(generations)


def _collect(current, changes, generations):
    # A claim may occur in different historical edits. Count its current
    # reports once, including separate assertions from the same writer.
    counts = {change.goal: [0, 0] for change in changes}
    for event in current.events:
        if event.kind != "assert" or event.id in current._log.retired:
            continue
        pair = counts.get(event.value.removeprefix("!"))
        if pair is not None:
            pair[event.value.startswith("!")] += 1
    rows = []
    for change, generation in zip(changes, generations, strict=True):
        support, opposition = counts[change.goal]
        rows.append(
            dict(
                format="premisewire/correction-answer/1",
                correction=change.correction,
                receiver=current.receiver,
                goal=change.goal,
                after=change.after,
                pin=current.pin,
                generation=generation,
                at_edit=change.status,
                status=_status(bool(support), bool(opposition)),
                support=support,
                opposition=opposition,
            )
        )
    return dict(format=_FORMAT, receiver=current.receiver, pin=current.pin, answers=rows)


def _group(readers, current, latest, *, store=None, fetch=None, packet=None):
    try:
        with _reserve(readers) as changes:
            receiver = current.receiver if store is None else store._empty.receiver

            def sample():
                return _sample(latest, receiver, changes, readers)

            grant = sample()
            target, generations = grant
            if store is not None:
                current = store.read()
            _require(type(current) is Journal and current.receiver == receiver)
            for change in changes:
                current._position(change.after)
            if current.pin != target:
                _require(store is not None)
                with store.session(target=current.pin) as session:
                    frame = fetch(current.pin, target)
                    if inspect.iscoroutine(frame):
                        frame.close()
                    _active(readers)
                    _require(type(frame) is bytes and sample() == grant)
                    current = session.apply(frame, target=target)
            _require(current.pin == target and current.receiver == receiver)
            result = _collect(current, changes, generations)
            if packet is not None:
                _require(canonical(result).encode() == packet)
            _require(sample() == grant)
            return result
    except Exception:
        # Suppress host errors, missing row positions and partial results.
        pass
    raise WireError(_ERROR)


def correction_group(readers: _Readers, current: Journal, *, latest: _Latest) -> dict:
    """Recompute all answers against a single journal and live group grant."""
    _require(type(current) is Journal)
    return _group(readers, current, latest)


def refresh_correction_group(
    readers: _Readers,
    store: JournalStore,
    *,
    latest: _Latest,
    fetch: Callable[[str, str], bytes],
) -> dict:
    """Catch up a separately authorized receiving journal once for the entire group."""
    _require(type(store) is JournalStore and callable(fetch))
    return _group(readers, None, latest, store=store, fetch=fetch)


def verify_correction_group(
    packet: bytes, readers: _Readers, current: Journal, *, latest: _Latest
) -> dict:
    """Verify exact group bytes under an independently supplied approval order and grant."""
    _require(type(packet) is bytes and 1 <= len(packet) <= 32768 and type(current) is Journal)
    return _group(readers, current, latest, packet=packet)
