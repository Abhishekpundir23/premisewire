"""A conventional application checks its own receipts using approved Rego policies."""

from hashlib import sha256

from premisewire import WireError, canonical
from premisewire.observer import build_feed

from ..policy_exchange.scenarios import lookup


def application(authority, load_feed, load_policy, rego, *, proposed=None):
    """Control with trusted structured approvals, a common capture decoder and local OPA."""
    initial = authority()
    sending = proposed is None
    denied = None if sending else {"action": "deny"}
    if initial["grant"] != "both":
        return denied
    # Rebuild the trusted collector format from the job captures, without using
    # the interval reader, queue verifier or contract decision format.
    feed = load_feed()
    current = build_feed(case_id=initial["case"], samples=feed["samples"])
    head = initial["opening"]
    opening = build_feed(case_id=initial["case"], samples=current["samples"][: head["revision"]])
    if (
        current != feed
        or current["digest"] != initial["expected"]
        or head["case"] != initial["case"]
        or len(opening["samples"]) != head["revision"]
        or opening["digest"] != head["digest"]
        or not opening["samples"][-1]
        or opening["samples"][-1]["fingerprint"] != head["fingerprint"]
    ):
        raise WireError("application history differs")
    facts = lookup(current, head)
    if initial != authority():
        return denied
    pin = initial["rego"]
    raw = load_policy(pin)
    if sha256(raw).hexdigest() != pin:
        raise WireError("application policy differs")
    if initial != authority():
        return denied
    states = rego(raw, facts)
    if initial != authority():
        return denied
    goals = initial["goals"]
    if (
        type(states) is not dict
        or states.keys() != set(goals)
        or any(
            status not in ("supported", "refuted", "unknown", "conflict")
            for status in states.values()
        )
    ):
        raise WireError("unexpected application decision")
    answers = [dict(goal=g, status=states[g]) for g in goals]
    payload = canonical(dict(host=initial, answers=answers)).encode()
    stamp = sha256(b"review-app/1\n" + payload + b"\n").digest()
    matches = stamp == proposed
    if initial != authority():
        return denied
    if sending:
        return stamp
    if not matches:
        raise WireError("application delivery differs")
    return dict(action="checked", answers=answers)
