"""Recheck a reviewer's saved questions after a release policy changes."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256

from .decision_table import (
    _DOMAIN,
    _FACTS,
    _INPUTS,
    Loader,
    PreparedTable,
    _snapshot,
    compare_tables,
    prepare_table,
)
from .model import WireError
from .observer import MAX_SAMPLES, _message
from .policy_queue import Authority, Feed
from .protocol import canonical
from .review_contract import _answers, _goals
from .review_interval import review_interval
from .scope import GRANTS
from .tracked import _case, _revision

MAX_NOTES = 64
MAX_REPORT = 512 * 1024
_COMPARISON = b"premisewire/rollout/1\n"
_RENEWAL = b"premisewire/note-renewal/1\n"
Stamp = Callable[[], bytes]


def _approval(value):
    if (
        type(value) is not dict
        or type(value.get("grant")) is not str
        or value["grant"] not in GRANTS
    ):
        raise WireError("expected an independent rollout grant")
    if value["grant"] != "both":
        return None
    if value.keys() != {"grant", "before", "after", "prior_revision", "notes"}:
        raise WireError("expected two approvals, a prior revision and saved notes")
    before, after = _snapshot(value["before"]), _snapshot(value["after"])
    prior = _revision(value["prior_revision"])
    if (
        before is None
        or after is None
        or any(before[k] != after[k] for k in ("case_id", "reviewer", "opening"))
        or before["table"]["goals"] != after["table"]["goals"]
        or before["table"]["artifact"] == after["table"]["artifact"]
        or before["epoch"] >= after["epoch"]
        or not before["opening"]["revision"] <= prior <= MAX_SAMPLES
    ):
        raise WireError("expected a later approval for the same review and a different table")
    return before, after, prior, _notes(value["notes"], before["table"]["goals"])


def _notes(items, approved_goals):
    if type(items) is not list or not 1 <= len(items) <= MAX_NOTES:
        raise WireError("expected 1–64 saved notes")
    notes = []
    seen = set()
    allowed = set(approved_goals)
    for item in items:
        if type(item) is not dict or item.keys() != {"id", "goals"}:
            raise WireError("expected a saved note ID and its goals")
        name, goals = _case(item["id"]), _goals(item["goals"])
        if name in seen or not allowed.issuperset(goals):
            raise WireError("expected unique note IDs and approved goals")
        seen.add(name)
        notes.append(dict(id=name, goals=goals))
    return notes


@dataclass(frozen=True, slots=True, init=False, repr=False)
class RolloutPlan:
    """An optional in-process index of affected goals for each stable fact triple."""

    _before: PreparedTable
    _after: PreparedTable
    _changes: tuple[frozenset[str], ...]

    def __init__(self, before: PreparedTable, after: PreparedTable):
        if hasattr(self, "_changes"):
            raise WireError("cannot replace a prepared rollout")
        groups = compare_tables(before, after)["groups"]
        changes = []
        for values in _INPUTS:
            facts = dict(zip(_FACTS, values, strict=True))
            changes.append(
                frozenset(
                    group["goal"]
                    for group in groups
                    if all(v in ("any", facts[k]) for k, v in group["when"].items())
                )
            )
        object.__setattr__(self, "_before", before)
        object.__setattr__(self, "_after", after)
        object.__setattr__(self, "_changes", tuple(changes))

    def __getstate__(self):
        raise TypeError("persist approved table bytes and rebuild the change index locally")

    def __setstate__(self, state):
        raise TypeError("prepare a rollout from approved tables")

    def _candidates(self, old, new):
        # A policy diff alone says nothing about a different set of input facts.
        if old != new:
            return None
        return self._changes[_INPUTS.index(tuple(old[k] for k in _FACTS))]


def prepare_rollout(before: PreparedTable, after: PreparedTable) -> RolloutPlan:
    """Share one policy comparison across cases. No evidence or grants are retained."""
    return RolloutPlan(before, after)


def _hash(domain, row):
    return sha256(domain + canonical(row).encode() + b"\n").digest()


def _decision(authority, interval, value):
    approval = authority["table"]
    if type(value) is PreparedTable:
        value._check(approval)
    else:
        value = prepare_table(value, approval)
    facts = {field: interval[field] for field in _FACTS}
    states = value.evaluate(facts)
    row = dict(
        interval,
        reviewer=authority["reviewer"],
        epoch=authority["epoch"],
        opening=authority["opening"],
        table=approval,
        answers=_answers(states, approval["goals"]),
    )
    return facts, states, _hash(_DOMAIN, row)


def _report(after, notes, old, new, plan, changed):
    old_facts, left, previous = old
    new_facts, right, current = new
    pair = dict(before=previous.hex(), after=current.hex())
    affected = None if plan is None else plan._candidates(old_facts, new_facts)
    rows = []
    for note in notes:
        differences = []
        if affected is None or not affected.isdisjoint(note["goals"]):
            differences = [
                dict(goal=g, before=left[g], after=right[g])
                for g in note["goals"]
                if left[g] != right[g]
            ]
        if differences:
            rows.append(dict(id=note["id"], action="reopen", changes=differences))
        else:
            receipt = _hash(_RENEWAL, dict(pair, **note)).hex()
            rows.append(dict(id=note["id"], action="renew", changes=[], receipt=receipt))
    return dict(
        action="checked",
        case=after["case_id"],
        reviewer=after["reviewer"],
        epoch=after["epoch"],
        evidence_changed=changed,
        comparison=_hash(_COMPARISON, dict(pair, notes=notes)).hex(),
        notes=rows,
    )


def _same(value, expected):
    # Python equality alone would conflate True and 1 in an untrusted report.
    if type(value) is not type(expected):
        return False
    if type(expected) is dict:
        return (
            value.keys() == expected.keys()
            and all(type(k) is str for k in value)
            and all(_same(value[k], v) for k, v in expected.items())
        )
    if type(expected) is list:
        return len(value) == len(expected) and all(
            _same(a, b) for a, b in zip(value, expected, strict=True)
        )
    return value == expected


def _rollout(authority, load_feed, load_table, load_stamp, plan, proposal):
    denied = {"action": "deny"}
    initial = _approval(authority())
    if initial is None:
        return denied
    before, after, prior, notes = initial
    if plan is not None:
        if type(plan) is not RolloutPlan:
            raise WireError("expected a prepared rollout")
        plan._before._check(before["table"])
        plan._after._check(after["table"])

    def current():
        return initial == _approval(authority())

    case = after["case_id"]
    feed = load_feed()
    if not current():
        return denied
    # Capture one canonical input before any later callback can mutate the
    # caller's copy. Check the old digest against the actual leading samples.
    target = _message(feed)
    scope = dict(case_id=case, opening=after["opening"], grant="both")
    live = review_interval(target, expected=after["expected"], **scope)
    if prior > live["revision"]:
        raise WireError("prior review is not a prefix of the current history")
    if prior == live["revision"] and before["expected"] == after["expected"]:
        past = live
    else:
        prefix = dict(target, samples=target["samples"][:prior], digest=before["expected"])
        try:
            past = review_interval(prefix, expected=before["expected"], **scope)
        except WireError as error:
            raise WireError("prior review is not a prefix of the current history") from error
    first = load_table(before["table"]["artifact"])
    if not current():
        return denied
    old = _decision(before, past, first)
    second = load_table(after["table"]["artifact"])
    if not current():
        return denied
    new = _decision(after, live, second)
    prior_stamp = load_stamp()
    if not current():
        return denied
    matches = type(prior_stamp) is bytes and prior_stamp == old[2]
    report = _report(after, notes, old, new, plan, prior != live["revision"])
    agrees = proposal is None or not matches or _same(proposal(), report)
    if not current():
        return denied
    if not matches:
        raise WireError("table delivery differs")
    if not agrees:
        raise WireError("rollout delivery differs")
    return report


def check_rollout(
    authority: Authority,
    load_feed: Feed,
    load_table: Loader,
    load_stamp: Stamp,
    *,
    plan: RolloutPlan | None = None,
) -> dict:
    """Return one complete review report, or withhold the entire result."""
    return _rollout(authority, load_feed, load_table, load_stamp, plan, None)


def verify_rollout(
    proposed: dict,
    authority: Authority,
    load_feed: Feed,
    load_table: Loader,
    load_stamp: Stamp,
    *,
    plan: RolloutPlan | None = None,
) -> dict:
    """Reconstruct the complete report locally. Never accept a supplied approval."""
    return _rollout(authority, load_feed, load_table, load_stamp, plan, lambda: proposed)
