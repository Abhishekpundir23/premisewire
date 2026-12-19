"""Compare complete release decisions across two independently approved policy engines."""

from collections.abc import Callable
from hashlib import sha256

from .interval_policy import _FIELDS, MAX_POLICY, _parse_policy
from .model import WireError
from .policy_queue import MAX_QUESTIONS, Authority, Feed, PolicyLoader, _approval, _derive, _digest
from .protocol import ATOM, canonical
from .review_interval import review_interval

MAX_REGO = 65536
Rego = Callable[[bytes, dict[str, str]], dict[str, str]]
_DOMAIN = b"premisewire/review-contract/1\n"
_STATUSES = ("supported", "refuted", "unknown", "conflict")


def _snapshot(record):
    approved = _approval(record, "contract")
    if approved is None:
        return None
    contract = record["contract"]
    if type(contract) is not dict or contract.keys() != {"wire", "rego", "goals"}:
        raise WireError("expected two approved policy digests and an ordered list of goals")
    goals = _goals(contract["goals"])
    approved["contract"] = dict(
        wire=_digest(contract["wire"]), rego=_digest(contract["rego"]), goals=goals
    )
    return approved


def _goals(goals):
    if type(goals) is not list or not 1 <= len(goals) <= MAX_QUESTIONS:
        raise WireError("expected 1–32 contract goals")
    if any(type(g) is not str or len(g) > 64 or not ATOM.fullmatch(g) for g in goals) or len(
        set(goals)
    ) != len(goals):
        raise WireError("expected distinct unsigned contract goals")
    return goals.copy()


def _answers(states, goals):
    if (
        type(states) is not dict
        or len(states) != len(goals)
        or any(type(k) is not str for k in states)
        or states.keys() != set(goals)
    ):
        raise WireError("policy results must cover exactly the approved goals")
    answers = []
    for goal in goals:
        status = states[goal]
        if type(status) is not str or status not in _STATUSES:
            raise WireError("expected a four-valued contract answer")
        answers.append(dict(goal=goal, status=status))
    return answers


def _evaluate(row, contract, load_policy, rego, current):
    goals = contract["goals"]
    pin = contract["wire" if rego is None else "rego"]
    raw = load_policy(pin)
    limit = MAX_POLICY if rego is None else MAX_REGO
    if type(raw) is not bytes or not 1 <= len(raw) <= limit or sha256(raw).hexdigest() != pin:
        raise WireError("expected bounded policy bytes matching the approved digest")
    # A slow load must not allow new disclosures to the local policy evaluator.
    if not current():
        return None
    if rego is None:
        if not raw.isascii():
            raise WireError("expected ASCII Wire policy")
        derived, _ = _derive(row, _parse_policy(raw, goals[0]))
        states = {g: derived[g] for g in goals if g in derived}
    else:
        states = rego(raw, {key: row[key] for key in _FIELDS})
    if not current():
        return None
    return _answers(states, goals)


def _delivery(
    authority, load_feed, load_policy, *, field, domain, snapshot, evaluate, rego, send, read_stamp
):
    """Shared five checks for preapproved local programs and artifacts."""
    denied = None if send else {"action": "deny"}
    initial = snapshot(authority())
    if initial is None:
        return denied

    if rego is not None and not callable(rego):
        raise WireError("expected a local Rego evaluator")

    def current():
        return initial == snapshot(authority())

    row = review_interval(
        load_feed(), **{k: initial[k] for k in ("case_id", "expected", "opening", "grant")}
    )
    if not current():
        return denied
    answers = evaluate(row, initial[field], load_policy, rego, current)
    if answers is None:
        return denied
    row.update({k: initial[k] for k in ("reviewer", "epoch", "opening", field)}, answers=answers)
    stamp = None
    matches = True
    if send or read_stamp is not None:
        stamp = sha256(domain + canonical(row).encode() + b"\n").digest()
        if read_stamp is not None:
            received = read_stamp()
            matches = type(received) is bytes and received == stamp
    if not current():
        return denied
    if not matches:
        raise WireError(f"{field} delivery differs")
    return stamp if send else row


def _contract(authority, load_feed, load_policy, *, rego=None, send=False, read_stamp=None):
    return _delivery(
        authority,
        load_feed,
        load_policy,
        field="contract",
        domain=_DOMAIN,
        snapshot=_snapshot,
        evaluate=_evaluate,
        rego=rego,
        send=send,
        read_stamp=read_stamp,
    )


def decide_contract(
    authority: Authority, load_feed: Feed, load_policy: PolicyLoader, *, rego: Rego | None = None
) -> dict:
    """Evaluate locally with Wire or a host-selected Rego evaluator."""
    return _contract(authority, load_feed, load_policy, rego=rego)


def offer_contract(
    authority: Authority, load_feed: Feed, load_policy: PolicyLoader, *, rego: Rego | None = None
) -> bytes | None:
    """Send a 32-byte stamp over the evidence, approved pair and ordered conclusions."""
    return _contract(authority, load_feed, load_policy, rego=rego, send=True)


def verify_contract(
    proposed: bytes,
    authority: Authority,
    load_feed: Feed,
    load_policy: PolicyLoader,
    *,
    rego: Rego | None = None,
) -> dict:
    """Independently evaluate locally. No proposed program is executed."""
    return _contract(authority, load_feed, load_policy, rego=rego, read_stamp=lambda: proposed)
