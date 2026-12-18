"""Render the first event in a checked review, independently of any model proposal."""

from .model import WireError
from .observer import MAX_SAMPLES
from .protocol import decode
from .recheck import _name

MAX_PROPOSAL = 512
_VERDICT = {"supported": "passed", "refuted": "failed", "unknown": "unknown"}
_UNDATED = {
    "access": "Access or confirmation changed.",
    "withheld": "The comparison was withheld.",
    "open": "An earlier issue remains open. No new event was reported.",
    "clear": "The review found no reason to revisit this note.",
}
_GAP = {"lost": "evidence became unavailable", "restored": "evidence became available again"}
_EVENTS = (*_VERDICT.values(), "expired", "renewed", "changed", *_UNDATED, *_GAP, "unsure")


def parse_proposal(proposal: str | bytes) -> dict:
    """Read one bounded JSON candidate. A well-formed proposal may still be incorrect."""
    if type(proposal) not in (str, bytes) or len(proposal) > MAX_PROPOSAL:
        raise WireError("expected review proposal JSON up to 512 bytes")
    try:
        raw = proposal.encode() if isinstance(proposal, str) else proposal
    except UnicodeError:
        raise WireError("invalid review proposal text") from None
    if len(raw) > MAX_PROPOSAL:
        raise WireError("review proposal exceeds 512 bytes")
    claim = decode(raw)
    if type(claim) is not dict or claim.keys() != {"event", "revision", "now"}:
        raise WireError("invalid review proposal fields")
    revision = claim["revision"]
    if (
        claim["event"] not in _EVENTS
        or claim["now"] not in ("unverified", "pass", "fail")
        or (
            revision is not None and (type(revision) is not int or not 1 <= revision <= MAX_SAMPLES)
        )
    ):
        raise WireError("invalid review proposal values")
    return claim


def _change(fields: dict) -> tuple[str, str]:
    if type(fields) is not dict or not fields or fields.keys() - {"status", "receipt_current"}:
        raise WireError("expected only changed review fields")
    for key, pair in fields.items():
        if type(pair) is not list or len(pair) != 2:
            raise WireError("expected two different field values")
        if key == "status":
            if any(type(v) is not str or v not in _VERDICT for v in pair):
                raise WireError("invalid build verdict")
        elif any(type(v) is not bool for v in pair):
            raise WireError("invalid receipt comparison")
        if pair[0] == pair[1]:
            raise WireError("expected two different field values")

    parts = []
    if "status" in fields:
        before, after = fields["status"]
        event = _VERDICT[after]
        parts.append(f"the build verdict changed from {before} to {after}")
    if "receipt_current" in fields:
        renewed = fields["receipt_current"][1]
        event = "renewed" if renewed else "expired"
        parts.append("the original receipt " + ("matched again" if renewed else "stopped matching"))
    return ("changed" if len(parts) == 2 else event), " and ".join(parts)


def _event(attention: str, cause: dict | None) -> tuple[str, int | None, str]:
    if type(attention) is not str or attention not in ("new", "open", "clear"):
        raise WireError("invalid review attention")
    if attention != "new":
        if cause is not None:
            raise WireError("only new activity can have a cause")
        return attention, None, _UNDATED[attention]

    if type(cause) is not dict or type(cause.get("kind")) is not str:
        raise WireError("expected a review cause")
    kind = cause["kind"]
    if kind in ("access", "withheld") and cause.keys() == {"kind"}:
        return kind, None, _UNDATED[kind]
    revision = cause.get("revision")
    if type(revision) is not int or not 2 <= revision <= MAX_SAMPLES:
        raise WireError("invalid review revision")
    if kind in _GAP and cause.keys() == {"kind", "revision"}:
        event, detail = kind, _GAP[kind]
    elif kind == "change" and cause.keys() == {"kind", "revision", "fields"}:
        event, detail = _change(cause["fields"])
    else:
        raise WireError("invalid review cause fields")
    return event, revision, f"At revision {revision}, {detail}."


def present_review(row: dict, *, proposal: str | bytes | None = None) -> dict:
    """Present trusted get_review_cause structuredContent. The host verifies it before use.

    The host is responsible for provenance, access and freshness. A match covers
    the three claim fields only. Display the host text independently of the comparison.
    """
    if type(row) is not dict or row.keys() != {"id", "attention", "cause"}:
        raise WireError("expected one checked review result")
    key = _name(row["id"])
    event, revision, detail = _event(row["attention"], row["cause"])
    claim = dict(event=event, revision=revision, now="unverified")
    comparison = "absent"
    if proposal is not None:
        try:
            candidate = parse_proposal(proposal)
        except WireError:
            comparison = "invalid"
        else:
            comparison = "matched" if claim == candidate else "mismatch"
    text = detail + " The current build needs a separate check."
    return dict(id=key, claim=claim, text=text, comparison=comparison)
