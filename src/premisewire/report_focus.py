"""Ask a shorter question about similar reports without changing their identities."""

import re

from .correction_panel import _Resolve
from .correction_target import _Latest
from .journal import Journal
from .protocol import canonical
from .report_menu import _Catalog, _label, _require, answer_report, report_menu


def _family(question, labels):
    # Favor the narrowest term shared by every best match. Preserve host order
    # and keep ties between equally narrow terms in question order.
    terms = dict.fromkeys(word.lower() for word in re.findall("[A-Za-z0-9]+", question))
    words = [set(label.lower().split()) for label in labels]
    scores = [len(row.intersection(terms)) for row in words]
    best = max(scores)
    leaders = {i for i, score in enumerate(scores) if score == best}
    selected = None
    for term in terms:
        hits = {i for i, row in enumerate(words) if term in row}
        if 2 <= len(hits) <= 4 and leaders <= hits:
            if selected is None or len(hits) < len(selected):
                selected = hits
    if selected is None:
        return list(range(len(labels)))
    return sorted(selected)


def _shorten(labels, indices):
    """Factor shared edges only when each middle can also stand on its own."""
    rows = [labels[i].split() for i in indices]
    if len(rows) > 1:
        padded = [f" {name.lower()} " for name in labels]
        # Never consume a whole label. Try longer prefixes first on ties.
        for total in range(min(map(len, rows)) - 1, 0, -1):
            for left in range(total, -1, -1):
                right = total - left
                prefix = rows[0][:left]
                suffix = rows[0][len(rows[0]) - right :]
                if any(r[:left] != prefix or r[len(r) - right :] != suffix for r in rows):
                    continue
                middles = [" ".join(r[left : len(r) - right]) for r in rows]
                if any(
                    f" {middle.lower()} " in other
                    for i, middle in zip(indices, middles, strict=True)
                    for j, other in enumerate(padded)
                    if i != j
                ):
                    continue
                return " ".join(prefix), middles, " ".join(suffix)
    return "", [labels[i] for i in indices], ""


def _focus(question, menu):
    labels = menu["labels"]
    indices = _family(question, labels)
    prefix, rows, suffix = _shorten(labels, indices)
    more = len(indices) < len(labels)
    # Count one blank in the heading and three words for "Show all reports".
    words = sum(len(row.split()) for row in rows)
    if prefix or suffix:
        words += len(prefix.split()) + len(suffix.split()) + 1
    if words + 3 * more >= sum(len(label.split()) for label in labels):
        prefix, rows, suffix, more = "", labels, "", False
    return dict(
        format="premisewire/report-focus/1",
        ticket=menu["ticket"],
        prefix=prefix,
        rows=rows,
        suffix=suffix,
        more=more,
    )


def report_focus(
    question: str,
    request_id: str,
    panel: bytes,
    current: Journal,
    *,
    catalog: _Catalog,
    latest: _Latest,
    resolve: _Resolve,
) -> dict:
    """Offer an ordered subset or all authorized names, with an optional shared heading."""
    menu = report_menu(
        question, request_id, panel, current, catalog=catalog, latest=latest, resolve=resolve
    )
    return _focus(question, menu)


def _reopen(saved, question, request_id, panel, current, catalog, latest, resolve):
    _require(type(saved) is bytes and 1 <= len(saved) <= 4096)
    menu = report_menu(
        question, request_id, panel, current, catalog=catalog, latest=latest, resolve=resolve
    )
    focus = _focus(question, menu)
    _require(saved == canonical(focus).encode())
    return menu, focus


def expand_report(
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
    """Recheck the short question before showing every name in the original menu."""
    menu, _ = _reopen(focus_bytes, question, request_id, panel, current, catalog, latest, resolve)
    return menu


def answer_focus(
    focus_bytes: bytes,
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
    """Only accept a confirmed full name from the short view, or an explicit decline."""
    if selection is not None:
        _label(selection)
    menu, focus = _reopen(
        focus_bytes, question, request_id, panel, current, catalog, latest, resolve
    )
    if selection is not None:
        _require(
            any(
                selection == " ".join(filter(None, (focus["prefix"], row, focus["suffix"])))
                for row in focus["rows"]
            )
        )
    # Keep the same final check and result as a full-menu confirmation, even
    # if the host revises access between resolving the name and releasing it.
    return answer_report(
        canonical(menu).encode(),
        selection,
        question,
        request_id,
        panel,
        current,
        catalog=catalog,
        latest=latest,
        resolve=resolve,
    )
