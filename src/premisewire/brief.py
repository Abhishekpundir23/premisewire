"""Keep a revision-bound decision independent of an agent's proposed answer."""

import re
from typing import Literal, TypedDict

from .acceptance import _packet
from .model import WireError
from .protocol import NAME, _hash, canonical, decode
from .temporal import assess_acceptance

MAX_CLAIM = 512
_CLAIM = "premisewire/claim/1"
_DECISIONS = ("rely", "refresh", "reject", "wait")
_REASONS = {
    "rely": "The recommendation is supported by the same evidence as at acceptance.",
    "refresh": "The recommendation is supported on different evidence. Request a new citation.",
    "refuted": "The evidence refutes the recommendation.",
    "unknown": "The evidence leaves the recommendation unresolved.",
    "conflict": "The evidence both supports and refutes the recommendation.",
    "authority_unreachable": "The authority could not be reached. Wait for a current publication.",
    "missing_inputs": "Required evidence is unavailable. Wait for the missing inputs.",
}


class Claim(TypedDict):
    format: Literal["premisewire/claim/1"]
    request: str
    node: str
    time: Literal["now"]
    decision: Literal["rely", "refresh", "reject", "wait"]
    revision: int | None
    citation: str


class Comparison(TypedDict):
    outcome: Literal["absent", "matched", "mismatch", "invalid"]
    differences: list[str]


class Brief(TypedDict):
    format: Literal["premisewire/brief/1"]
    assessment: dict
    claim: Claim
    explanation: str
    comparison: Comparison


def _proposal(wire: object) -> dict | None:
    """Check only the optional proposal. Invalid data never replaces a checked result."""
    if isinstance(wire, dict):
        # Structured callers need no serialization. The schema's fixed lengths
        # and ASCII alphabets bound every well-formed claim below MAX_CLAIM.
        if len(wire) != len(Claim.__required_keys__):
            return None
        claim = dict.copy(wire)
    elif isinstance(wire, (str, bytes)) and len(wire) <= MAX_CLAIM:
        try:
            raw = wire.encode() if isinstance(wire, str) else wire
            if len(raw) > MAX_CLAIM:
                return None
            claim = decode(raw)
            encoded = canonical(claim).encode()
            if raw not in (encoded, encoded + b"\n"):
                return None
        except (WireError, UnicodeError, RecursionError):
            return None
    else:
        return None
    if not isinstance(claim, dict) or claim.keys() != Claim.__required_keys__:
        return None
    if any(type(v) is not str for k, v in claim.items() if k != "revision"):
        return None
    rev = claim["revision"]
    if (
        claim["format"] != _CLAIM
        or not NAME.fullmatch(claim["request"])
        or not NAME.fullmatch(claim["node"])
        or claim["time"] not in ("now", "at_acceptance")
        or claim["decision"] not in (*_DECISIONS, "abstain")
        or (rev is not None and (type(rev) is not int or not 1 <= rev < 2**53))
        or not re.fullmatch("[0-9a-f]{64}", claim["citation"])
    ):
        return None
    return claim


def _compare(expected: Claim, proposal: object) -> Comparison:
    if proposal is None:
        return {"outcome": "absent", "differences": []}
    candidate = _proposal(proposal)
    if candidate is None:
        return {"outcome": "invalid", "differences": []}
    differences = sorted(k for k in candidate if candidate[k] != expected[k])
    return {
        "outcome": "mismatch" if differences else "matched",
        "differences": differences,
    }


def present_acceptance(wire: dict | str | bytes, *, proposal: object = None, **trusted) -> Brief:
    """Replay an acceptance and produce a current claim, independent of the proposal.

    Supply the same trusted keyword arguments as assess_acceptance. Present the
    returned claim. Never use the proposal as the displayed decision or treat
    a matching claim as validation of any accompanying free text.
    """
    # Decode once at the boundary so the ID and replay use the same snapshot
    # even when the caller supplied a mutable dict.
    record = _packet(wire)
    assessment = assess_acceptance(record, **trusted)
    now = assessment["now"]
    claim: Claim = {
        "format": _CLAIM,
        "request": assessment["request"],
        "node": assessment["node"],
        "time": "now",
        "decision": now["decision"],
        "revision": now["revision"],
        "citation": _hash([_CLAIM, record["id"], assessment]),
    }
    reason = now["decision"]
    if reason == "wait":
        reason = now["availability"]
    elif reason == "reject":
        reason = now["status"]
    return {
        "format": "premisewire/brief/1",
        "assessment": assessment,
        "claim": claim,
        "explanation": _REASONS[reason],
        "comparison": _compare(claim, proposal),
    }
