"""Add the missing report names without reassigning any visible choice."""

from hashlib import sha256

from .correction_panel import _Resolve
from .correction_target import _Latest
from .journal import Journal
from .protocol import canonical
from .report_focus import _reopen
from .report_menu import _Catalog, _label, _require, answer_report


def _append(saved, question, request_id, panel, current, catalog, latest, resolve):
    menu, focus = _reopen(saved, question, request_id, panel, current, catalog, latest, resolve)
    _require(focus["more"])
    first = [
        " ".join(filter(None, (focus["prefix"], row, focus["suffix"]))) for row in focus["rows"]
    ]
    shown = set(first)
    extra = [name for name in menu["labels"] if name not in shown]
    _require(extra and len(first) + len(extra) == len(menu["labels"]))
    packet = dict(
        format="premisewire/report-append/1",
        focus=sha256(saved).hexdigest(),
        labels=extra,
    )
    return packet, menu, first + extra


def append_reports(
    focus_bytes: bytes,
    question: str,
    request_id: str,
    panel: bytes,
    current: Journal,
    *,
    catalog: _Catalog,
    latest: _Latest,
    resolve: _Resolve,
) -> dict:
    """Recheck a partial view and return only the remaining permitted names."""
    packet, _, _ = _append(
        focus_bytes, question, request_id, panel, current, catalog, latest, resolve
    )
    return packet


def answer_append(
    focus_bytes: bytes,
    append_bytes: bytes,
    selection: tuple[int, str] | None,
    question: str,
    request_id: str,
    panel: bytes,
    current: Journal,
    *,
    catalog: _Catalog,
    latest: _Latest,
    resolve: _Resolve,
) -> dict | None:
    """Check both original packets and a confirmed (one-based position, full name) or decline."""
    _require(type(append_bytes) is bytes and 1 <= len(append_bytes) <= 4096)
    if selection is not None:
        _require(type(selection) is tuple and len(selection) == 2)
        slot, name = selection
        _require(type(slot) is int and 1 <= slot <= 32)
        _label(name)
    packet, menu, names = _append(
        focus_bytes, question, request_id, panel, current, catalog, latest, resolve
    )
    _require(append_bytes == canonical(packet).encode())
    if selection is not None:
        # A slot in the growing display may refer to a different report at
        # the same position in the full menu. Never use one as the other.
        _require(slot <= len(names) and names[slot - 1] == name)
    return answer_report(
        canonical(menu).encode(),
        None if selection is None else name,
        question,
        request_id,
        panel,
        current,
        catalog=catalog,
        latest=latest,
        resolve=resolve,
    )
