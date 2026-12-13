"""Compose agent policies, compare their receipts and trace shared corrections."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from .engine import _canonical_rules, _dependencies, _Graph, _graph, _propagate, _status
from .model import Rule, WireError
from .protocol import MAX_BYTES, NAME, _atom, _hash, _Log, canonical, parse
from .receipt import _active_facts
from .transition import _active, _explain_states

_FORMAT = "premisewire/network/1"
_TRACE = "premisewire/trace/1"
_DECISION = "premisewire/decision/1"


@dataclass(frozen=True, slots=True)
class _Node:
    goal: str
    uses: dict[str, str]
    log: _Log
    graph: _Graph
    inputs: set[str]
    dependencies: set[str]


@dataclass(frozen=True, slots=True)
class _Network:
    name: str
    nodes: dict[str, _Node]  # Parent before consumer.


def _lines(text: str) -> Iterator[tuple[int, str]]:
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise WireError("expected a network of at most 8 MiB")
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if line and not line.startswith("#"):
            yield number, line


def _compile_node(goal: str, lines: list[str]) -> _Node:
    uses: dict[str, str] = {}
    body = []
    for line in lines:
        parts = line.split()
        if parts[0] == "use":
            if body or len(parts) != 4 or parts[2] != "as" or not NAME.fullmatch(parts[1]):
                raise WireError("expected use <node> as <input> before the wire header")
            parent, alias = parts[1], parts[3]
            _atom(alias)
            if len(uses) >= 31:
                raise WireError("at most 31 upstream nodes per decision")
            if alias in uses or parent in uses.values():
                raise WireError("expected distinct upstream nodes and input names")
            uses[alias] = parent
            continue
        if parts[:2] == ["source", "links"]:
            raise WireError("links is reserved for upstream decisions")
        if not body and parts[:2] != ["wire", "1"]:
            raise WireError("expected wire 1 <session> after node links")
        body.append(line)
    if uses:
        body.insert(1, "source links " + " ".join(sorted(uses)))
    policy, events = parse("\n".join(body))
    log = _Log(policy, events)
    if "links" in log.tips:
        raise WireError("local events cannot write upstream decisions")
    inputs = {a for source, names in policy.sources.items() if source != "links" for a in names}
    if inputs.intersection(uses):
        raise WireError("upstream inputs cannot also have local writers")
    graph = _graph(_canonical_rules(policy))
    if goal not in inputs and goal not in uses and goal not in graph:
        raise WireError(f"undeclared goal {goal!r}")
    relevant = _dependencies(goal, graph)
    if not uses.keys() <= relevant:
        raise WireError("each upstream input must be a dependency of the goal")
    return _Node(goal, uses, log, graph, inputs, relevant)


def _parse_network(text: str) -> _Network:
    lines = _lines(text)
    header = next(lines, (0, ""))[1].split()
    if len(header) != 3 or header[:2] != ["network", "1"]:
        raise WireError("expected network 1 <name>")
    _atom(header[2])
    blocks: dict[str, tuple[str, list[str]]] = {}
    for number, line in lines:
        parts = line.split()
        if parts[0] == "node":
            if len(parts) != 3 or not NAME.fullmatch(parts[1]) or parts[1] in blocks:
                raise WireError(f"line {number}: expected node <unique name> <goal>")
            _atom(parts[2])
            if len(blocks) >= 32:
                raise WireError("a network allows at most 32 nodes")
            body: list[str] = []
            blocks[parts[1]] = (parts[2], body)
        elif blocks:
            body.append(line)
        else:
            raise WireError(f"line {number}: expected a node")
    if not blocks:
        raise WireError("expected at least one node")
    nodes = {}
    sessions = set()
    links = 0
    for name, (goal, body) in blocks.items():
        try:
            node = _compile_node(goal, body)
        except WireError as exc:
            raise WireError(f"node {name}: {exc}") from exc
        if node.log.policy.name in sessions:
            raise WireError("each node must have a distinct wire session")
        sessions.add(node.log.policy.name)
        unknown = set(node.uses.values()) - blocks.keys()
        if unknown:
            raise WireError(f"node {name}: unknown upstream node {min(unknown)!r}")
        links += len(node.uses)
        if links > 128:
            raise WireError("a network allows at most 128 links")
        nodes[name] = node
    graph = TopologicalSorter({k: sorted(nodes[k].uses.values()) for k in sorted(nodes)})
    try:
        return _Network(header[2], {k: nodes[k] for k in graph.static_order()})
    except CycleError as exc:
        raise WireError("cyclic network dependency") from exc


def _pair(before: str, after: str) -> tuple[_Network, _Network]:
    old, new = _parse_network(before), _parse_network(after)
    _check_extension(old, new)
    return old, new


def _check_extension(old: _Network, new: _Network) -> None:
    """Check every writer, including those outside the selected decision."""
    _check_prefixes(old.name, _prefixes(old), new)


def _prefixes(network: _Network) -> dict:
    """The information needed to validate a successor without storing evidence."""
    return {
        name: [node.goal, node.uses, node.log.pid, node.log.cursor()]
        for name, node in network.nodes.items()
    }


def _check_prefixes(network_name: str, prefixes: dict, new: _Network) -> None:
    if network_name != new.name or prefixes.keys() != new.nodes.keys():
        raise WireError("expected the same network and node names")
    for name, (goal, uses, policy, cursor) in prefixes.items():
        node = new.nodes[name]
        if (goal, uses, policy) != (node.goal, node.uses, node.log.pid):
            raise WireError(f"node {name}: changed goal, links or policy")
        try:
            node.log.check_prefix(cursor)
        except WireError as exc:
            raise WireError(f"node {name}: earlier history is not a prefix: {exc}") from exc


def _unavailable(network: _Network, names: Iterable[str]) -> set[str]:
    if isinstance(names, (str, bytes, dict)) or not isinstance(names, Iterable):
        raise WireError("expected a collection of unavailable node names")
    absent = set()
    for name in names:
        if not isinstance(name, str) or name not in network.nodes or name in absent:
            raise WireError("expected distinct declared nodes for unavailable")
        absent.add(name)
    return absent


def _decision(node: _Node, parents: dict) -> str:
    # Only a node's own active, relevant observations and its parents' four
    # states affect the answer. Receipt identity also follows evidence changes.
    active = _active(node.log)
    inputs = {a: _status(a in active, "!" + a in active) for a in node.inputs}
    inputs.update({a: parents[source]["status"] for a, source in node.uses.items()})
    return _propagate(inputs, node.graph)[0][node.goal]


def _capture(network: _Network, absent: set[str]) -> dict:
    rows: dict[str, dict] = {}
    for name, node in network.nodes.items():
        log = node.log
        local = status = receipt = None
        if name not in absent:
            local = _hash(_active_facts(log.by_id.values(), log.retired, node.dependencies))
            refs = {a: [source, rows[source]["receipt"]] for a, source in node.uses.items()}
            if all(parent_receipt is not None for _, parent_receipt in refs.values()):
                status = _decision(node, rows)
                receipt = _hash(
                    [_DECISION, network.name, name, log.pid, node.goal, local, status, refs]
                )
        rows[name] = {
            "goal": node.goal,
            "policy": log.pid,
            "snapshot": log.digest(),
            "uses": dict(node.uses),
            "local": local,
            "status": status,
            "receipt": receipt,
        }
    result = {
        "format": _FORMAT,
        "name": network.name,
        "unavailable": sorted(absent),
        "nodes": rows,
    }
    return {**result, "fingerprint": _hash(result)}


def capture_network(source: str, *, unavailable: Iterable[str] = ()) -> dict:
    """Evaluate linked decisions. Withhold any decision missing an upstream snapshot."""
    network = _parse_network(source)
    return _capture(network, _unavailable(network, unavailable))


def trace_network(before: str, after: str, *, unavailable: Iterable[str] = ()) -> dict:
    """Replay two append-only histories and trace which earlier decisions need review."""
    old, new = _pair(before, after)
    return _trace(old, new, _unavailable(new, unavailable))


def _trace(old: _Network, new: _Network, absent: set[str]) -> dict:
    return _compare_captures(_capture(old, set()), _capture(new, absent), new)


def _compare_captures(start: dict, end: dict, new: _Network) -> dict:
    """Use only locally evaluated captures from a validated history chain."""
    absent = set(end["unavailable"])
    changes: dict[str, dict] = {}
    groups: dict[str, list[str]] = {s: [] for s in ("changed", "renew", "blocked", "current")}
    for name, node in new.nodes.items():
        a, b = start["nodes"][name], end["nodes"][name]
        local_changed = None if name in absent else a["local"] != b["local"]
        via = sorted(p for p in node.uses.values() if changes[p]["state"] != "current")
        origins = {item for p in via for item in changes[p]["origins"]}
        missing = {item for p in via for item in changes[p]["missing"]}
        if local_changed or name in absent:
            origins.add(name)
        if name in absent:
            missing.add(name)
        if missing:
            state = "blocked"
        elif a["receipt"] == b["receipt"]:
            state = "current"
        elif a["status"] == b["status"]:
            state = "renew"
        else:
            state = "changed"
        groups[state].append(name)
        changes[name] = {
            "state": state,
            "local_changed": local_changed,
            "origins": sorted(origins),
            "via": via,
            "missing": sorted(missing),
        }
    return {
        "format": _TRACE,
        "before": start,
        "after": end,
        "review": sorted(changes.keys() - set(groups["current"])),
        **{state: sorted(names) for state, names in groups.items()},
        "nodes": changes,
    }


def verify_trace(report: dict, *, before: str, after: str, unavailable: Iterable[str] = ()) -> dict:
    """Recompute the entire comparison from the recipient's trusted source documents."""
    rebuilt = trace_network(before, after, unavailable=unavailable)
    try:
        matches = isinstance(report, dict) and canonical(report) == canonical(rebuilt)
    except (ValueError, TypeError, RecursionError) as exc:
        raise WireError("malformed network comparison") from exc
    if not matches:
        raise WireError("network comparison differs from the replay of the trusted sources")
    return rebuilt


def _qualify(name: str, literal: str, aliases: dict[str, str]) -> str:
    atom = literal.removeprefix("!")
    scoped = aliases.get(atom, f"{name}:{atom}")
    return "!" + scoped if literal.startswith("!") else scoped


def _local_state(name: str, node: _Node) -> set[str]:
    return {
        _qualify(name, literal, {})
        for literal in _active(node.log)
        if literal.removeprefix("!") in node.dependencies
    }


def explain_network(
    before: str, after: str, target: str, *, unavailable: Iterable[str] = ()
) -> dict:
    """Explain a decision change using original inputs, counting a shared source only once."""
    old, new = _pair(before, after)
    absent = _unavailable(new, unavailable)
    change = _explain(old, new, target, absent)
    return {
        "node": target,
        "before_snapshot": _capture(old, set())["fingerprint"],
        "after_snapshot": _capture(new, absent)["fingerprint"],
        **change,
    }


def _scope(new: _Network, target: str) -> set[str]:
    needed = {target}
    for name, node in reversed(new.nodes.items()):
        if name in needed:
            needed.update(node.uses.values())
    return needed


def _explain(old: _Network, new: _Network, target: str, absent: set[str]) -> dict:
    if not isinstance(target, str) or target not in new.nodes:
        raise WireError("expected a declared target node")
    needed = _scope(new, target)
    if missing := sorted(needed & absent):
        raise WireError("cannot explain a decision with unavailable nodes: " + ", ".join(missing))

    # Resolve links to the actual upstream goals, never to synthetic claims.
    # When one source reaches the target by several routes, each hypothetical
    # change switches all those routes together, including direct aliases.
    goals: dict[str, str] = {}
    rules = []
    start: set[str] = set()
    end: set[str] = set()
    for name, node in new.nodes.items():
        if name not in needed:
            continue
        aliases = {a: goals[p] for a, p in node.uses.items()}
        goals[name] = _qualify(name, node.goal, aliases)
        start.update(_local_state(name, old.nodes[name]))
        end.update(_local_state(name, node))
        for head, group in node.graph.items():
            if head not in node.dependencies:
                continue
            for rule in group:
                body = tuple(_qualify(name, literal, aliases) for literal in rule.body)
                rules.append(Rule(f"{name}:{rule.id}", _qualify(name, rule.head, aliases), body))
    return _explain_states(_graph(rules), goals[target], start, end)
