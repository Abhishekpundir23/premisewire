"""Offline view of an evaluated network trace. Only the readout includes all agents."""

from graphlib import TopologicalSorter
from html import escape
from importlib.resources import files
from string import Template

from .followup import _review_step

_STEPS = {
    "withdraw": "Withdraw advice",
    "pause": "Pause for review",
    "refresh": "Refresh citation",
    "keep": "Keep receipt",
    "request": "Request evidence",
}

_LABELS = {
    "changed": "Verdict changed",
    "renew": "Renew receipt",
    "blocked": "Blocked",
    "current": "Current",
}


def _code(name: str) -> str:
    return f"<code>{escape(name)}</code>"


def _names(names: list[str]) -> str:
    return ", ".join(map(_code, names))


def _levels(report: dict) -> list[list[str]]:
    """Keep both branches of a shared correction, listing each destination once."""
    order = TopologicalSorter({name: report["nodes"][name]["via"] for name in report["review"]})
    order.prepare()
    levels = []
    while order.is_active():
        row = sorted(order.get_ready())
        levels.append(row)
        order.done(*row)
    return levels


def _headline(report: dict) -> str:
    count, total = len(report["review"]), len(report["nodes"])
    if count == 0:
        return "Every receipt is current."
    if total == 1:
        return "One recommendation needs review."
    verb = "needs" if count == 1 else "need"
    return f"{count} of {total} recommendations {verb} review."


def _context(report: dict, order: list[str]) -> str:
    nodes = report["nodes"]
    if not order:
        return "Every recommendation still has the same verdict and supporting evidence."
    changed = [name for name in order if nodes[name]["local_changed"]]
    missing = report["after"]["unavailable"]
    for name in order:
        via, origins = nodes[name]["via"], nodes[name]["origins"]
        if not missing and len(changed) == 1 and len(via) == 2 and len(origins) == 1:
            return (
                f"The paths through {_code(via[0])} and {_code(via[1])} meet at {_code(name)}. "
                f"Both trace back to {_code(origins[0])}."
            )

    def agents(names: list[str]) -> str:
        if sum(map(len, names)) > 72 or len(names) > 5:
            return f"{len(names)} agents"
        return _names(names)

    parts = []
    if changed:
        parts.append(f"Local evidence changed at {agents(changed)}.")
    if missing:
        parts.append(f"Waiting for evidence from {agents(missing)}.")
    return " ".join(parts)


def _edge(start: tuple[int, int], end: tuple[int, int], vertical: bool) -> str:
    x, y = start
    a, b = end
    if vertical:
        mid = (y + b) // 2
        curve = f"{x} {mid} {a} {mid} {a} {b - 5}"
        tip = f"M{a - 4} {b - 8}l4 8 4 -8Z"
    else:
        mid = (x + a) // 2
        curve = f"{mid} {y} {mid} {b} {a - 5} {b}"
        tip = f"M{a - 8} {b - 4}l8 4 -8 4Z"
    return f'<path class="branch" d="M{x} {y}C{curve}"/><path class="arrow" d="{tip}"/>'


def _flow(levels: list[list[str]], nodes: dict, *, vertical: bool) -> str:
    # Fit a bounded diagram at reading size. On dense graphs the table's
    # explicit parent lists avoid ambiguous crossings and tiny type.
    step, gap, height = (154, 36, 60) if vertical else (180, 65, 64)
    cols, rows = len(levels), max(map(len, levels))
    if vertical:
        cols, rows = rows, cols
    dx, dy = (step + 12, height + gap) if vertical else (step + gap, height + 12)
    w, h = (cols - 1) * dx + step, (rows - 1) * dy + height
    starts = {}
    cards, edges = [], []
    for i, group in enumerate(levels):
        for j, name in enumerate(group):
            if vertical:
                x, y = (cols - len(group)) * dx // 2 + j * dx, i * dy
            else:
                x, y = i * dx, (rows - len(group)) * dy // 2 + j * dy
            cx, cy = x + step // 2, y + height // 2
            starts[name] = (cx, y + height) if vertical else (x + step, cy)
            end = (cx, y - 2) if vertical else (x - 2, cy)
            for source in nodes[name]["via"]:
                edges.append(_edge(starts[source], end, vertical))
            state = nodes[name]["state"]
            cards.append(
                f'<g class="{escape(state)}" transform="translate({x} {y})">'
                f'<rect width="{step}" height="{height}" rx="9"/>'
                f'<text x="14" y="25" class="name">{escape(name)}</text>'
                f'<circle cx="18" cy="43" r="4"/>'
                f'<text x="28" y="47" class="action">{_LABELS[state]}</text></g>'
            )
    size = "narrow" if vertical else "wide"
    return (
        f'<svg class="flow {size}" aria-hidden="true" viewBox="-2 -2 {w + 4} {h + 4}" '
        f'style="max-width:{w + 4}px">{"".join(edges)}{"".join(cards)}</svg>'
    )


def _map(levels: list[list[str]], nodes: dict) -> str:
    if not 2 <= len(levels) <= 4 or max(map(len, levels)) > 3:
        return ""
    # A link spanning more than one stage could run through another label.
    previous = set()
    for group in levels:
        for name in group:
            if len(name) > 15 or set(nodes[name]["via"]) - previous:
                return ""
        previous = set(group)
    result = _flow(levels, nodes, vertical=False)
    if max(map(len, levels)) <= 2:
        result += _flow(levels, nodes, vertical=True)
    return result


def _reason(name: str, row: dict, refs: dict[str, str]) -> str:
    def labels(names: list[str]) -> str:
        return _names([refs.get(key, key) for key in names])

    if row["state"] == "current":
        return "Active evidence matches."
    lines = []
    if row["local_changed"]:
        lines.append("Local evidence changed.")
    if row["via"]:
        lines.append(f"Via {labels(row['via'])}")
    if row["missing"]:
        lines.append(f"Waiting on {labels(row['missing'])}")
    others = sorted(set(row["origins"]) - {name} - set(row["missing"]))
    if others and others != row["via"]:
        lines.append(f"Origin{'s' if len(others) > 1 else ''} {labels(others)}")
    return "<br>".join(lines)


def _row(name: str, report: dict, refs: dict[str, str]) -> str:
    row = report["nodes"][name]
    earlier, later = (report[key]["nodes"][name] for key in ("before", "after"))
    state = row["state"]
    label = _LABELS[state]
    if earlier["status"] == "supported":
        label = _STEPS[_review_step(report, name, None)["action"]]
    prefix = f'<span class="ref">{refs[name]}</span> ' if refs else ""
    now = "Unavailable" if later["status"] is None else escape(later["status"].capitalize())
    return (
        f'<tr><th scope="row">{prefix}{_code(name)}<small>{_code(later["goal"])}</small></th>'
        f'<td data-label="Before">{escape(earlier["status"].capitalize())}</td>'
        f'<td data-label="Now">{now}</td>'
        f'<td data-label="Review"><span class="label {escape(state)}">{label}</span></td>'
        f'<td data-label="Evidence"><span>{_reason(name, row, refs)}</span></td></tr>'
    )


def render_trace(report: dict) -> str:
    """Render trace_network output without source documents, scripts or remote assets."""
    levels = _levels(report)
    order = [name for group in levels for name in group]
    # Long repeated references can make a single table row taller than a
    # printed page. Number those rows and retain each name in full once.
    names = order + report["current"]
    dense = any(
        sum(len(parent) for field in ("via", "origins", "missing") for parent in row[field]) > 128
        for row in report["nodes"].values()
    )
    refs = {name: f"#{i:02d}" for i, name in enumerate(names, 1)} if dense else {}
    template = files("premisewire").joinpath("static", "network-report.html")
    return Template(template.read_text(encoding="utf-8")).substitute(
        network=escape(report["after"]["name"]),
        headline=_headline(report),
        context=_context(report, order),
        diagram=_map(levels, report["nodes"]),
        rows="\n".join(_row(name, report, refs) for name in names),
        before=escape(report["before"]["fingerprint"]),
        after=escape(report["after"]["fingerprint"]),
        **{state: len(report[state]) for state in _LABELS},
    )
