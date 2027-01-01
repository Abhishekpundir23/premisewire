"""Confirm a visible report by name before showing its current checked answer."""

import re
from hashlib import sha256

from .correction_panel import _Resolve, verify_correction_panel
from .correction_target import _Latest
from .journal import Journal, _check_pin
from .model import WireError
from .protocol import _hash, canonical

_ERROR = "Current report unavailable."
_Catalog = tuple[tuple[str, str], ...]


def _require(valid):
    if not valid:
        raise WireError(_ERROR)


def _label(text):
    _require(type(text) is str and 1 <= len(text) <= 64)
    _require(re.fullmatch(r"[A-Za-z0-9]+(?: [A-Za-z0-9]+)*", text))


def _names(catalog):
    _require(type(catalog) is tuple and 1 <= len(catalog) <= 32)
    names = {}
    seen = set()
    for item in catalog:
        _require(type(item) is tuple and len(item) == 2)
        key, label = item
        _require(type(key) is str)
        _check_pin(key)
        _label(label)
        _require(key not in names and label.lower() not in seen)
        names[key] = label
        seen.add(label.lower())
    return names


def _read(question, request_id, panel, current, catalog, latest, resolve):
    try:
        _require(type(question) is str and 1 <= len(question) <= 512)
        _require(question.strip(" ") and len(question.encode()) <= 512)
        _require(not re.search(r"[\x00-\x1f\x7f-\x9f]", question))
        _require(type(request_id) is str and re.fullmatch(r"[0-9a-f]{32}", request_id))
        names = _names(catalog)
        # Only independently displayable reports belong in this catalog.
        sections = tuple((key,) for key in names)
        checked = verify_correction_panel(panel, sections, current, latest=latest, resolve=resolve)
        rows = checked["answers"]
        labels = [names[row["correction"]] for row in rows]
        ticket = _hash(
            dict(
                format="premisewire/report-context/1",
                question=question,
                request=request_id,
                panel=sha256(panel).hexdigest(),
                labels=labels,
            )
        )
        return dict(format="premisewire/report-menu/1", labels=labels, ticket=ticket), rows
    except Exception:
        # Keep host errors and the identity of any missing approval private.
        pass
    raise WireError(_ERROR)


def report_menu(
    question: str,
    request_id: str,
    panel: bytes,
    current: Journal,
    *,
    catalog: _Catalog,
    latest: _Latest,
    resolve: _Resolve,
) -> dict:
    """Offer authorized names in host order, without answers or evidence."""
    menu, _ = _read(question, request_id, panel, current, catalog, latest, resolve)
    return menu


def answer_report(
    menu_bytes: bytes,
    selection: str | None,
    question: str,
    request_id: str,
    panel: bytes,
    current: Journal,
    *,
    catalog: _Catalog,
    latest: _Latest,
    resolve: _Resolve,
) -> dict | None:
    """Recheck the original menu and a trusted explicit selection. None declines."""
    _require(type(menu_bytes) is bytes and 1 <= len(menu_bytes) <= 4096)
    if selection is not None:
        _label(selection)
    menu, rows = _read(question, request_id, panel, current, catalog, latest, resolve)
    _require(menu_bytes == canonical(menu).encode())
    if selection is None:
        return None
    for label, row in zip(menu["labels"], rows, strict=True):
        if label == selection:
            return dict(
                label=label,
                status=row["status"],
                support=row["support"],
                opposition=row["opposition"],
            )
    raise WireError(_ERROR)
