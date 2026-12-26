"""Check eligibility for review. This neither interprets the request nor changes history."""

import inspect
import re
from collections.abc import Callable

from .build_refresh import _digest
from .journal import Journal
from .model import WireError
from .protocol import MAX_EVENTS, NAME, _check_evidence, _hash, canonical, decode

_FORMAT = "premisewire/correction-target/1"
_Latest = Callable[[], dict | None]


def _inputs(journal, request, proposal, writer, latest):
    if type(journal) is not Journal:
        raise WireError("expected a local journal")
    if (
        type(writer) is not str
        or not NAME.fullmatch(writer)
        or writer not in journal._log.policy.sources
    ):
        raise WireError("expected a declared writer")
    if type(request) is not str:
        raise WireError("expected a correction request")
    _check_evidence(request)
    if proposal is not None and (
        type(proposal) is not str
        or not proposal.startswith(writer + ":")
        or not re.fullmatch(r"[1-9][0-9]{0,3}", proposal[len(writer) + 1 :])
        or int(proposal[len(writer) + 1 :]) > MAX_EVENTS
    ):
        raise WireError("expected a local assertion ID or null")
    if (
        not callable(latest)
        or inspect.iscoroutinefunction(latest)
        or inspect.isasyncgenfunction(latest)
        or inspect.isgeneratorfunction(latest)
    ):
        raise WireError("expected a synchronous permission reader")


def _sample(latest, pin, writer):
    try:
        state = latest()
    except Exception:
        raise WireError("correction permission unavailable") from None
    if (
        type(state) is not dict
        or len(state) != 3
        or any(type(k) is not str for k in state)
        or type(state.get("pin")) is not str
        or state["pin"] != pin
        or type(state.get("writer")) is not str
        or state["writer"] != writer
        or type(state.get("generation")) is not int
        or not 1 <= state["generation"] <= 2147483647
    ):
        raise WireError("expected current correction permission")
    # A reader may reuse a mutable dictionary. Keep only the checked scalar.
    return state["generation"]


def _evaluate(journal, request, proposal, writer, latest):
    pin = journal.pin
    generation = _sample(latest, pin, writer)
    log = journal._log
    event = log.by_id.get(proposal)
    active = proposal is None or (
        event is not None and event.kind == "assert" and proposal not in log.retired
    )
    if _sample(latest, pin, writer) != generation or journal.pin != pin:
        raise WireError("correction context changed during check")
    if not active:
        raise WireError("expected an active local assertion")
    return dict(format=_FORMAT, context=_hash([pin, writer, generation, request]), target=proposal)


def check_correction_target(
    journal: Journal, request: str, proposal: str | None, *, writer: str, latest: _Latest
) -> dict:
    """Check a suggested assertion or explicit clarification against current permission."""
    _inputs(journal, request, proposal, writer, latest)
    return _evaluate(journal, request, proposal, writer, latest)


def verify_correction_target(
    data: bytes,
    journal: Journal,
    request: str,
    proposal: str | None,
    *,
    writer: str,
    latest: _Latest,
) -> dict:
    """Recheck a private packet from independently held inputs before displaying it."""
    _inputs(journal, request, proposal, writer, latest)
    if type(data) is not bytes or len(data) > 512:
        raise WireError("expected at most 512 correction target bytes")
    saved = decode(data)
    if (
        type(saved) is not dict
        or not _digest(saved.get("context"))
        or canonical(dict(format=_FORMAT, context=saved["context"], target=proposal)).encode()
        != data
    ):
        raise WireError("expected the canonical correction target packet")
    current = _evaluate(journal, request, proposal, writer, latest)
    if current != saved:
        raise WireError("correction target differs from current context")
    return current
