"""Conventional reader for the study's prevalidated, append-only network pairs.

This baseline ignores free-text labels, checksums and permissions. It assumes
matching policies and immutable writer prefixes, as checked by the study host.
"""

from dataclasses import dataclass, field
from functools import cache


@dataclass
class _Node:
    goal: str
    links: dict[str, str] = field(default_factory=dict)
    rules: list[tuple[str, list[str]]] = field(default_factory=list)
    events: dict[str, tuple[str, str]] = field(default_factory=dict)


def _read(source):
    nodes = {}
    for line in source.split("\n"):
        parts = line.split()
        if not parts or parts[0].startswith("#") or parts[0] in ("network", "wire", "source"):
            continue
        if parts[0] == "node":
            node = nodes[parts[1]] = _Node(parts[2])
        elif parts[0] == "use":
            node.links[parts[3]] = parts[1]
        elif parts[0] == "rule":
            node.rules.append((parts[2], parts[4::2]))
        else:
            node.events[parts[0]] = (parts[1], parts[2])
    return nodes


def _sign(literal):
    return "-" if literal.startswith("!") else "+"


def _snapshot(nodes, target):
    """Collect positive and negative votes, plus all relevant live observation IDs."""
    live = {}
    for name, node in nodes.items():
        facts = live[name] = {}
        for eid, (op, value) in node.events.items():
            if op == "+":
                facts[eid] = value
            else:
                del facts[value]

    scope, records = set(), set()

    @cache
    def votes(name, atom):
        scope.add(name)
        node = nodes[name]
        if atom in node.links:
            parent = node.links[atom]
            return votes(parent, nodes[parent].goal)
        signs = set()
        for eid, value in live[name].items():
            if value.removeprefix("!") == atom:
                signs.add(_sign(value))
                records.add((name, eid))
        for head, body in node.rules:
            if head.removeprefix("!") != atom:
                continue
            # Visit every premise even on a blocked path. Each sign needs
            # unanimous support, so a conflict cannot satisfy a premise.
            matches = [votes(name, term.removeprefix("!")) == {_sign(term)} for term in body]
            if all(matches):
                signs.add(_sign(head))
        return signs

    result = votes(target, nodes[target].goal)
    status = {
        (False, False): "unknown",
        (True, False): "supported",
        (False, True): "refuted",
        (True, True): "conflict",
    }["+" in result, "-" in result]
    return status, scope, records


def replay(before: str, after: str, target: str, unavailable: list[str]) -> dict:
    """Check the selected decision by following its dependencies back to live IDs."""
    first, _, previous = _snapshot(_read(before), target)
    last, scope, current = _snapshot(_read(after), target)
    missing = sorted(scope.intersection(unavailable))
    return {
        "before": first,
        "after": None if missing else last,
        "current": not missing and previous == current,
        "missing": missing,
    }


def _events(events, exclude=()):
    rows = (f"{eid} {op} {value}" for eid, (op, value) in events.items() if eid not in exclude)
    return "; ".join(rows) or "none"


def history(before: str, after: str, target: str, unavailable: list[str]) -> str:
    """Print local event IDs once and keep each node's names in its own scope."""
    old = _read(before)
    rows = [f"Target {target}", "Unavailable " + (", ".join(sorted(unavailable)) or "none")]
    for name, node in _read(after).items():
        earlier = old[name].events
        rows.append(f"Node {name} exports {node.goal}")
        rows.extend(f"{alias} = verdict of {parent}" for alias, parent in node.links.items())
        rows.extend(f"{head} <- {' & '.join(body)}" for head, body in node.rules)
        rows.append("Earlier: " + _events(earlier))
        rows.append("Added: " + _events(node.events, earlier))
    return "\n".join(rows)
