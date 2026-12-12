"""Canonical event streams, prefix cursors and deterministic replica merging."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import asdict
from graphlib import CycleError, TopologicalSorter

from .model import Event, Policy, Rule, WireError

MAX_EVENTS = 2048
MAX_BYTES = 8 * 1024 * 1024
MAX_PACKET = 8 * 1024 * 1024
NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}")
ATOM = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z0-9_-]+)*")
VERSION = "premisewire/1"


def canonical(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _hash(value: object) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise WireError("duplicate JSON key")
        result[key] = value
    return result


def _invalid(value):
    raise WireError("expected strings and integers only")


def decode(data: str | bytes):
    """Strict I-JSON subset. No floats, duplicate keys or unpaired surrogates."""
    try:
        if isinstance(data, bytes):
            data = data.decode("utf-8")
        if len(data.encode()) > MAX_PACKET:
            raise WireError("JSON exceeds 8 MiB")
        obj = json.loads(
            data, object_pairs_hook=_unique, parse_constant=_invalid, parse_float=_invalid
        )
        canonical(obj).encode()
        return obj
    except WireError:
        raise
    except (ValueError, RecursionError) as exc:
        raise WireError("invalid UTF-8 JSON") from exc


def _atom(name: str) -> None:
    if not isinstance(name, str) or len(name) > 64 or not ATOM.fullmatch(name):
        raise WireError("expected a lowercase atom of at most 64 characters")


def validate_policy(policy: Policy) -> None:
    _atom(policy.name)
    if not 1 <= len(policy.sources) <= 32 or len(policy.rules) > 128:
        raise WireError("expected 1–32 sources and at most 128 rules")
    inputs = set()
    for name, values in policy.sources.items():
        if not NAME.fullmatch(name) or not values or len(values) != len(set(values)):
            raise WireError("invalid source name, empty permissions or duplicate input")
        for value in values:
            _atom(value)
            inputs.add(value)
    derived = set()
    ids = set()
    graph = TopologicalSorter()
    for rule in policy.rules:
        if not NAME.fullmatch(rule.id) or rule.id in ids:
            raise WireError(f"invalid or repeated rule id {rule.id!r}")
        ids.add(rule.id)
        head = rule.head.removeprefix("!")
        _atom(head)
        if head in inputs:
            raise WireError(f"{head} cannot be both input and derived")
        derived.add(head)
        if not 1 <= len(rule.body) <= 16:
            raise WireError(f"rule {rule.id} requires 1–16 premises")
        atoms = [s.removeprefix("!") for s in rule.body]
        if len(set(atoms)) != len(atoms):
            raise WireError(f"repeated or contradictory premise in {rule.id}")
        graph.add(head, *atoms)
    if len(inputs | derived) > 128:
        raise WireError("more than 128 distinct atoms")
    for rule in policy.rules:
        for lit in rule.body:
            if lit.removeprefix("!") not in inputs | derived:
                raise WireError(f"undeclared premise {lit!r} in {rule.id}")
    try:
        graph.prepare()
    except CycleError as exc:
        raise WireError("cyclic rule dependency") from exc


def policy_id(policy: Policy) -> str:
    validate_policy(policy)
    return _hash(
        [
            VERSION,
            policy.name,
            {k: sorted(v) for k, v in policy.sources.items()},
            sorted([r.id, r.head, sorted(r.body)] for r in policy.rules),
        ]
    )


def _check_evidence(text: str) -> None:
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 512
        or re.search(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]", text)
    ):
        raise WireError(
            "evidence must be 1–512 characters without control codes or directional overrides"
        )


class _Log:
    """A session has one totally ordered log per writer. No wall-clock tie breaks."""

    def __init__(self, policy: Policy, events: Iterable[Event] = ()):
        self.policy = policy
        self.pid = policy_id(policy)
        self.by_id: dict[str, Event] = {}
        self.tips: dict[str, list[str]] = {}
        self.retired: set[str] = set()
        for event in events:
            self.append(event)

    def issue(self, agent: str, kind: str, value: str, evidence: str) -> Event:
        if not isinstance(agent, str):
            raise WireError("expected agent name")
        hashes = self.tips.get(agent, [])
        event = Event(
            agent, len(hashes) + 1, kind, value, evidence, hashes[-1] if hashes else self.pid
        )
        self.append(event)
        return event

    def append(self, event: Event) -> None:
        if (
            not isinstance(event, Event)
            or not all(
                isinstance(s, str)
                for s in (event.agent, event.kind, event.value, event.evidence, event.prev)
            )
            or type(event.seq) is not int
        ):
            raise WireError("invalid event fields")
        if len(self.by_id) >= MAX_EVENTS:
            raise WireError("event limit of 2048 reached")
        if event.agent not in self.policy.sources:
            raise WireError(f"undeclared agent {event.agent!r}")
        _check_evidence(event.evidence)
        hashes = self.tips.setdefault(event.agent, [])
        if event.seq != len(hashes) + 1 or event.prev != (hashes[-1] if hashes else self.pid):
            raise WireError(f"gap or divergent history at {event.id}")
        if event.kind == "assert":
            if event.value.removeprefix("!") not in self.policy.sources[event.agent]:
                raise WireError(f"{event.agent} may not assert {event.value!r}")
        elif event.kind == "retract":
            target = self.by_id.get(event.value)
            if (
                not target
                or target.agent != event.agent
                or target.kind != "assert"
                or target.id in self.retired
            ):
                raise WireError("only an active assertion from the same writer can be retracted")
            self.retired.add(target.id)
        else:
            raise WireError("event kind must be assert or retract")
        hashes.append(_hash(asdict(event)))
        self.by_id[event.id] = event

    def cursor(self) -> dict:
        return {agent: [len(chain), chain[-1]] for agent, chain in sorted(self.tips.items())}

    def digest(self) -> str:
        return _hash([self.pid, self.cursor()])

    def check_prefix(self, cursor: dict) -> None:
        if not isinstance(cursor, dict):
            raise WireError("invalid cursor")
        for agent, tip in cursor.items():
            chain = self.tips.get(agent, [])
            if not (
                isinstance(tip, list)
                and len(tip) == 2
                and type(tip[0]) is int
                and 0 < tip[0] <= MAX_EVENTS
                and agent in self.policy.sources
                and isinstance(tip[1], str)
                and re.fullmatch("[a-f0-9]{64}", tip[1])
            ):
                raise WireError(f"invalid checkpoint for {agent}")
            if tip[0] > len(chain):
                raise WireError(
                    f"unavailable prefix for {agent} (need {tip[0]}, have {len(chain)})"
                )
            if chain[tip[0] - 1] != tip[1]:
                raise WireError(f"divergent prefix for {agent} at event {tip[0]}")


def make_event(
    policy: Policy, events: Iterable[Event], agent: str, kind: str, value: str, evidence: str
) -> Event:
    return _Log(policy, events).issue(agent, kind, value, evidence)


def digest(policy: Policy, events: Iterable[Event]) -> str:
    return _Log(policy, events).digest()


def cursor(policy: Policy, events: Iterable[Event]) -> dict:
    return _Log(policy, events).cursor()


def packet(policy: Policy, events: Iterable[Event], since: dict | None = None) -> dict:
    """Send full history or the suffix after a verified common checkpoint."""
    log = _Log(policy, events)
    base = {} if since is None else since
    log.check_prefix(base)
    rows = [
        asdict(e)
        for e in sorted(log.by_id.values(), key=lambda e: (e.agent, e.seq))
        if e.seq > base.get(e.agent, [0])[0]
    ]
    return {
        "format": VERSION,
        "policy": log.pid,
        "base": base,
        "events": rows,
        "digest": log.digest(),
    }


def load_packet(
    policy: Policy,
    local: Iterable[Event],
    data: str | bytes | dict,
    *,
    writers: Iterable[str] | None = None,
) -> tuple[Event, ...]:
    """Validate a complete sender view, then merge it atomically with a local log.

    Bind writers to an authenticated upstream identity in the enclosing transport.
    """
    if isinstance(data, bytes) and data.startswith(b"PWB"):
        from .binary import _decode

        obj = _decode(policy, data)
    else:
        obj = decode(data) if not isinstance(data, dict) else data
    if not isinstance(obj, dict) or set(obj) != {"format", "policy", "base", "events", "digest"}:
        raise WireError("invalid packet fields")
    result = _Log(policy, local)
    if obj["format"] != VERSION or obj["policy"] != result.pid:
        raise WireError("different protocol or policy")
    base = obj["base"]
    result.check_prefix(base)
    remote = _Log(policy, (e for e in result.by_id.values() if e.seq <= base.get(e.agent, [0])[0]))
    if not isinstance(obj["events"], list) or len(obj["events"]) > MAX_EVENTS:
        raise WireError("invalid packet events")
    allowed = None
    if writers is not None:
        allowed = set()
        for writer in [writers] if isinstance(writers, str) else writers:
            if not isinstance(writer, str) or writer not in policy.sources:
                raise WireError("expected a declared writer")
            allowed.add(writer)
    for row in obj["events"]:
        if not isinstance(row, dict) or set(row) != set(Event.__dataclass_fields__):
            raise WireError("invalid event schema")
        event = Event(**row)
        remote.append(event)
        known = result.by_id.get(event.id)
        if known is not None:
            if known != event:
                raise WireError(f"writer fork at {event.id}")
        else:
            if allowed is not None and event.agent not in allowed:
                raise WireError(f"unexpected writer {event.agent}")
            result.append(event)
    if remote.digest() != obj["digest"]:
        raise WireError("sender digest mismatch")
    return tuple(result.by_id.values())


def parse(source: str) -> tuple[Policy, tuple[Event, ...]]:
    """Compile one document, preserving source arrival order for replay."""
    if not isinstance(source, str) or len(source.encode("utf-8", "replace")) > MAX_BYTES:
        raise WireError("expected a document of at most 8 MiB")
    name = None
    sources = {}
    rules = []
    log = None
    for number, line in enumerate(source.split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            parts = line.split()
            if name is None:
                if len(parts) != 3 or parts[:2] != ["wire", "1"]:
                    raise WireError("expected wire 1 <session>")
                name = parts[2]
            elif parts[0] == "source" and log is None:
                if len(parts) < 3 or parts[1] in sources:
                    raise WireError("expected a unique source and its allowed inputs")
                sources[parts[1]] = tuple(parts[2:])
            elif parts[0] == "rule" and log is None:
                if (
                    len(parts) < 5
                    or parts[3] != "<-"
                    or any(x != "&" for x in parts[5::2])
                    or len(parts) % 2 == 0
                ):
                    raise WireError("expected rule <id> <head> <- <literal> [& <literal> ...]")
                rules.append(Rule(parts[1], parts[2], tuple(parts[4::2])))
            else:
                if log is None:
                    log = _Log(Policy(name, sources, tuple(rules)))
                fields = line.split(maxsplit=3)
                if len(fields) != 4 or fields[1] not in ("+", "-"):
                    raise WireError('expected agent:seq +/- value "evidence" after declarations')
                eid, op, value, raw = fields
                evidence = decode(raw)
                event = log.issue(
                    eid.partition(":")[0], "assert" if op == "+" else "retract", value, evidence
                )
                if event.id != eid:
                    raise WireError(f"expected event id {event.id}")
        except WireError as exc:
            raise WireError(f"line {number}: {exc}") from exc
    if name is None:
        raise WireError("missing wire header")
    if log is None:
        log = _Log(Policy(name, sources, tuple(rules)))
    return log.policy, tuple(log.by_id.values())


def render(policy: Policy, events: Iterable[Event]) -> str:
    log = _Log(policy, events)
    lines = [f"wire 1 {policy.name}"]
    for agent, atoms in policy.sources.items():
        lines.append(f"source {agent} {' '.join(atoms)}")
    for rule in policy.rules:
        lines.append(f"rule {rule.id} {rule.head} <- {' & '.join(rule.body)}")
    for e in log.by_id.values():
        op = "+" if e.kind == "assert" else "-"
        lines.append(f"{e.id} {op} {e.value} {canonical(e.evidence)}")
    return "\n".join(lines) + "\n"
