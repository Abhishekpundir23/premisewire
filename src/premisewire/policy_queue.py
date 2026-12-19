"""Evaluate an ordered review queue under a single, repeatedly checked grant."""

from collections.abc import Callable
from hashlib import sha256

from .challenge import _pin
from .engine import _graph, _propagate
from .interval_policy import _FIELDS, _policy
from .model import WireError
from .observer import _Message
from .protocol import ATOM, canonical
from .review_interval import review_interval
from .scope import GRANTS
from .tracked import _case, _revision

MAX_QUESTIONS = 32
MAX_POLICIES = 8
_DOMAIN = b"premisewire/policy-queue/1\n"
_REQUIRED = {"case", "expected", "opening", "grant", "reviewer", "epoch"}
_STATES = {"yes": "supported", "no": "refuted", "unknown": "unknown"}
Authority = Callable[[], dict]
Feed = Callable[[], _Message]
PolicyLoader = Callable[[str], bytes]


def _digest(value):
    if type(value) is not str:
        raise WireError("expected a policy or history digest")
    return _pin(value)


def _approval(record, field):
    """Keep no references into the host's mutable approval or question list."""
    if (
        type(record) is not dict
        or type(record.get("grant")) is not str
        or record["grant"] not in GRANTS
    ):
        raise WireError("expected a current queue grant")
    if record["grant"] != "both":
        return None
    if record.keys() != _REQUIRED | {field}:
        raise WireError("expected complete queue authority")
    case = _case(record["case"])
    head = record["opening"]
    if (
        type(head) is not dict
        or head.keys() != {"case", "revision", "fingerprint", "digest"}
        or _case(head["case"]) != case
    ):
        raise WireError("expected an opening for the authorized case")
    opening = dict(
        case=case,
        revision=_revision(head["revision"]),
        fingerprint=_digest(head["fingerprint"]),
        digest=_digest(head["digest"]),
    )
    return dict(
        case_id=case,
        expected=_digest(record["expected"]),
        opening=opening,
        grant="both",
        reviewer=_case(record["reviewer"]),
        epoch=_revision(record["epoch"]),
    )


def _snapshot(record):
    initial = _approval(record, "questions")
    if initial is None:
        return None
    items = record["questions"]
    if type(items) is not list or not 1 <= len(items) <= MAX_QUESTIONS:
        raise WireError("expected 1–32 queue questions")
    questions = []
    policies = set()
    for item in items:
        if type(item) is not dict or item.keys() != {"policy", "goal"}:
            raise WireError("expected exactly a policy digest and a goal")
        pin = _digest(item["policy"])
        goal = item["goal"]
        if type(goal) is not str or len(goal) > 64 or not ATOM.fullmatch(goal):
            raise WireError("expected an unsigned queue goal")
        if (pin, goal) in questions:
            raise WireError("duplicate queue question")
        questions.append((pin, goal))
        policies.add(pin)
    if len(policies) > MAX_POLICIES:
        raise WireError("expected at most eight queue policies")
    initial["questions"] = questions
    return initial


def _derive(row, policy):
    # The same forward-chaining kernel as single evaluation, without computing
    # counterfactual repair plans or producing observation logs for each goal.
    inputs = {"interval.checked": "supported"}
    inputs.update({atom: _STATES[row[key]] for key, atom in _FIELDS.items()})
    graph = _graph(list(policy.rules))
    states, fired = _propagate(inputs, graph)
    return {key: states[key] for key in graph}, sorted(fired)


def _answers(row, questions, load_policy, current):
    compiled = {}
    answers = []
    for pin, goal in questions:
        if pin not in compiled:
            policy = _policy(load_policy(pin), pin, goal)
            compiled[pin] = _derive(row, policy)
            if not current():
                return None
        derived, fired_ids = compiled[pin]
        if goal not in derived:
            raise WireError("expected a goal derived by its queue policy")
        answers.append(dict(policy=pin, goal=goal, status=derived[goal], fired=fired_ids.copy()))
    return answers


def _queue(authority, load_feed, load_policy, *, send=False, read_stamp=None):
    denied = None if send else {"action": "deny"}
    initial = _snapshot(authority())
    if initial is None:
        return denied

    def current():
        return initial == _snapshot(authority())

    row = review_interval(
        load_feed(), **{k: initial[k] for k in ("case_id", "expected", "opening", "grant")}
    )
    if not current():
        return denied
    answers = _answers(row, initial["questions"], load_policy, current)
    if answers is None:
        return denied
    row.update(epoch=initial["epoch"], reviewer=initial["reviewer"], answers=answers)
    stamp = None
    matches = True
    if send or read_stamp is not None:
        stamp = sha256(_DOMAIN + canonical(row).encode() + b"\n").digest()
        if read_stamp is not None:
            incoming = read_stamp()
            matches = type(incoming) is bytes and incoming == stamp
    # A withdrawal takes precedence over disclosing even a comparison result.
    if not current():
        return denied
    if not matches:
        raise WireError("queue delivery differs")
    return stamp if send else row


def decide_queue(authority: Authority, load_feed: Feed, load_policy: PolicyLoader) -> dict:
    """Return all decisions or a single denial. No state survives this request."""
    return _queue(authority, load_feed, load_policy)


def offer_queue(authority: Authority, load_feed: Feed, load_policy: PolicyLoader) -> bytes | None:
    """Bind the ordered decisions, reviewer, epoch and evidence in one 32-byte stamp."""
    return _queue(authority, load_feed, load_policy, send=True)


def verify_queue(
    proposed: bytes, authority: Authority, load_feed: Feed, load_policy: PolicyLoader
) -> dict:
    """Recompute a whole delivery before returning any result. Requires fresh authority."""
    return _queue(authority, load_feed, load_policy, read_stamp=lambda: proposed)
