"""A portable, complete decision table for three ternary release facts."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from itertools import product

from .model import WireError
from .policy_queue import Authority, Feed, _approval, _digest
from .review_contract import MAX_REGO, Rego, _answers, _delivery, _evaluate, _goals

MAX_TABLE = 4096
_DOMAIN = b"premisewire/decision-table/1\n"
_FACTS = ("current", "continuous", "citation")
_VALUES = {"yes": "Y", "no": "N", "unknown": "U"}
_CODES = {"supported": "S", "refuted": "R", "conflict": "C", "unknown": "U"}
_STATUS = {value: key for key, value in _CODES.items()}
_INPUTS = tuple(product(_VALUES, repeat=3))
_KEYS = tuple("".join(_VALUES[x] for x in row) for row in _INPUTS)


def _header(pin, goals):
    return f"pwtable 1\nrego {pin}\nfacts {' '.join(_FACTS)}\ngoals {' '.join(goals)}\n"


def compile_table(raw: bytes, *, rego_pin: str, goals: list[str], evaluate: Rego) -> bytes:
    """Sample a trusted deterministic evaluator twice. The result still needs approval."""
    pin = _digest(rego_pin)
    order = _goals(goals)
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_REGO or sha256(raw).hexdigest() != pin:
        raise WireError("expected approved Rego bytes")
    if not callable(evaluate):
        raise WireError("expected a local Rego evaluator")

    def query(values):
        result = evaluate(raw, dict(zip(_FACTS, values, strict=True)))
        return "".join(_CODES[a["status"]] for a in _answers(result, order))

    rows = [query(values) for values in _INPUTS]
    for values, previous in zip(reversed(_INPUTS), reversed(rows), strict=True):
        if query(values) != previous:
            raise WireError("policy results changed during compilation")
    body = "".join(f"{key} {row}\n" for key, row in zip(_KEYS, rows, strict=True))
    return (_header(pin, order) + body).encode("ascii")


def _binding(value):
    if type(value) is not dict or value.keys() != {"artifact", "rego", "goals"}:
        raise WireError("expected approved artifact, source and ordered goals")
    return dict(
        artifact=_digest(value["artifact"]),
        rego=_digest(value["rego"]),
        goals=_goals(value["goals"]),
    )


def _snapshot(record):
    initial = _approval(record, "table")
    if initial is not None:
        initial["table"] = _binding(record["table"])
    return initial


def _pinned(raw, pin):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_TABLE or sha256(raw).hexdigest() != pin:
        raise WireError("expected bounded table bytes matching the approved digest")


def _parse(raw, binding):
    if not raw.isascii():
        raise WireError("expected an ASCII table")
    text = raw.decode("ascii")
    prefix = _header(binding["rego"], binding["goals"])
    if not text.startswith(prefix) or not text.endswith("\n"):
        raise WireError("expected the approved table header and a final newline")
    lines = text[len(prefix) : -1].split("\n")
    if len(lines) != len(_KEYS):
        raise WireError("expected 27 table rows")
    rows = []
    for key, line in zip(_KEYS, lines, strict=True):
        codes = line[4:]
        if (
            not line.startswith(key + " ")
            or len(codes) != len(binding["goals"])
            or any(c not in _STATUS for c in codes)
        ):
            raise WireError("invalid, duplicate or misplaced table row")
        rows.append(codes)
    return tuple(rows)


def _lookup(rows, goals, facts):
    if (
        type(facts) is not dict
        or facts.keys() != set(_FACTS)
        or any(type(v) is not str or v not in _VALUES for v in facts.values())
    ):
        raise WireError("expected exactly three ternary release facts")
    key = "".join(_VALUES[facts[field]] for field in _FACTS)
    return {goal: _STATUS[code] for goal, code in zip(goals, rows[_KEYS.index(key)], strict=True)}


@dataclass(frozen=True, slots=True, init=False, repr=False)
class PreparedTable:
    """A verified policy only. No feed, reviewer, grant or decision is cached."""

    _artifact: str
    _rego: str
    _goals: tuple[str, ...]
    _rows: tuple[str, ...]

    def __init__(self, raw: bytes, binding: dict):
        if hasattr(self, "_rows"):
            raise WireError("cannot replace a prepared decision table")
        approved = _binding(binding)
        _pinned(raw, approved["artifact"])
        rows = _parse(raw, approved)
        object.__setattr__(self, "_artifact", approved["artifact"])
        object.__setattr__(self, "_rego", approved["rego"])
        object.__setattr__(self, "_goals", tuple(approved["goals"]))
        object.__setattr__(self, "_rows", rows)

    # Frozen slot dataclasses otherwise synthesize a state loader that
    # replaces validated rows without going through the constructor.
    def __getstate__(self):
        raise TypeError("persist the approved table bytes, not a prepared table")

    def __setstate__(self, state):
        raise TypeError("prepare a table from its approved bytes")

    def _check(self, binding):
        if (self._artifact, self._rego, self._goals) != (
            binding["artifact"],
            binding["rego"],
            tuple(binding["goals"]),
        ):
            raise WireError("prepared table differs from current approval")

    def evaluate(self, facts: dict[str, str]) -> dict[str, str]:
        """Look up an exact fact triple locally, without performing a review."""
        return _lookup(self._rows, self._goals, facts)


def prepare_table(raw: bytes, binding: dict) -> PreparedTable:
    """Check every row against an independently approved artifact digest and header."""
    return PreparedTable(raw, binding)


def _group_patterns():
    # Prefer the largest complete subcubes, then a stable fact/value order.
    # No approximation is allowed. Singletons cover any remaining cells.
    domain = (*_VALUES, "any")
    for wildcards in (3, 2, 1, 0):
        for pattern in product(domain, repeat=3):
            if pattern.count("any") != wildcards:
                continue
            covered = frozenset(
                i
                for i, triple in enumerate(_INPUTS)
                if all(p == "any" or p == v for p, v in zip(pattern, triple, strict=True))
            )
            yield pattern, covered


def compare_tables(before: PreparedTable, after: PreparedTable) -> dict:
    """Group exactly the changed inputs per goal. A comparison never renews a receipt."""
    if (
        type(before) is not PreparedTable
        or type(after) is not PreparedTable
        or before._goals != after._goals
    ):
        raise WireError("compare two approved tables with the same ordered goals")
    groups = []
    changed_rows = set()
    changed_answers = 0
    patterns = list(_group_patterns())
    for index, goal in enumerate(before._goals):
        changes = {}
        for n, (left, right) in enumerate(zip(before._rows, after._rows, strict=True)):
            change = left[index], right[index]
            if change[0] != change[1]:
                changed_rows.add(n)
                changed_answers += 1
                changes.setdefault(change, set()).add(n)
        for (old, new), remaining in changes.items():
            for pattern, covered in patterns:
                if covered <= remaining:
                    groups.append(
                        dict(
                            goal=goal,
                            before=_STATUS[old],
                            after=_STATUS[new],
                            when=dict(zip(_FACTS, pattern, strict=True)),
                            count=len(covered),
                        )
                    )
                    remaining.difference_update(covered)
                    if not remaining:
                        break
    return dict(
        before=before._artifact,
        after=after._artifact,
        changed_rows=len(changed_rows),
        changed_answers=changed_answers,
        groups=groups,
    )


Loader = Callable[[str], bytes | PreparedTable]


def _evaluate_table(row, binding, load_policy, rego, current):
    if rego is not None:
        return _evaluate(row, binding, load_policy, rego, current)
    value = load_policy(binding["artifact"])
    prepared = type(value) is PreparedTable
    if prepared:
        value._check(binding)
    else:
        _pinned(value, binding["artifact"])
    if not current():
        return None
    facts = {field: row[field] for field in _FACTS}
    states = (
        value.evaluate(facts)
        if prepared
        else _lookup(_parse(value, binding), binding["goals"], facts)
    )
    if not current():
        return None
    return _answers(states, binding["goals"])


def _table(authority, load_feed, load_policy, *, rego=None, send=False, read_stamp=None):
    return _delivery(
        authority,
        load_feed,
        load_policy,
        field="table",
        domain=_DOMAIN,
        snapshot=_snapshot,
        evaluate=_evaluate_table,
        rego=rego,
        send=send,
        read_stamp=read_stamp,
    )


def decide_table(
    authority: Authority, load_feed: Feed, load_policy: Loader, *, rego: Rego | None = None
) -> dict:
    """Use a table or evaluate its source with a host-supplied callback."""
    return _table(authority, load_feed, load_policy, rego=rego)


def offer_table(
    authority: Authority, load_feed: Feed, load_policy: Loader, *, rego: Rego | None = None
) -> bytes | None:
    """Stamp the complete approval and answers or send nothing on denial."""
    return _table(authority, load_feed, load_policy, rego=rego, send=True)


def verify_table(
    proposed: bytes,
    authority: Authority,
    load_feed: Feed,
    load_policy: Loader,
    *,
    rego: Rego | None = None,
) -> dict:
    """Verify a delivery against current authority, exact policy and trusted observations."""
    return _table(authority, load_feed, load_policy, rego=rego, read_stamp=lambda: proposed)
