"""Refresh a late exchange against an independently observed successor.

A is the original baseline, B the observation behind a late reply, and C
the new target. The observer and sender validate all three. The recipient
holds A and the earlier exchange. It never trusts that an omitted row held
its value just because a verdict stayed the same.
"""

from collections.abc import Callable
from struct import Struct

from .challenge import (
    _FIELDS,
    _MAX_WIRE,
    _REQUEST,
    _WITNESS,
    _object,
    _pin,
    _raw,
    _request,
    _seal,
    _wire,
    answer_challenge,
    challenge_seal,
    plan_challenge,
    verify_challenge,
)
from .challenge_binary import _pack_row, _read_rows
from .github import _PHASE, _number, _relation
from .model import WireError
from .protocol import _hash

_FORMAT = "premisewire/refresh/1"
_HEADER = Struct(">4s32s32sQHHH")


def _successor(a, b, c):
    # Call only after both full challenges have validated the captures.
    _relation(b, c)
    if c["fingerprint"] in (a["fingerprint"], b["fingerprint"]):
        raise WireError("refresh needs a distinct successor capture")


def _renew(old, new):
    return _hash(["premisewire/refresh-seal/1", old, new])


def refresh_seal(a: dict, b: dict, c: dict, *, case_id: str, fields=_FIELDS) -> str:
    """Observer commitment for an ordered triple, independent of proposed values."""
    old = challenge_seal(a, b, case_id=case_id, fields=fields)
    new = challenge_seal(a, c, case_id=case_id, fields=fields)
    _successor(a, b, c)
    return _renew(old, new)


def _selected(question, witness=None):
    rows = (question if witness is None else witness)["rows"]
    return dict(zip(question["ask"], rows, strict=True))


def refresh_challenge(a: dict, b: dict, c: dict, request: dict | str | bytes) -> dict:
    """Send only the new rows needed to reconstruct the canonical A to C proof."""
    original = _request(request)
    old = answer_challenge(a, b, original)
    question = plan_challenge(a, c, case_id=original["case"], claim=original["claim"])
    fresh = answer_challenge(a, c, question)
    _successor(a, b, c)
    cache = _selected(original, old)
    return dict(
        format=_FORMAT,
        request=old["request"],
        after=fresh["after"],
        attempt=fresh["attempt"],
        changed=fresh["changed"],
        ask=question["ask"],
        rows=[
            None if cache.get(i) == row else row for i, row in _selected(question, fresh).items()
        ],
    )


def _shape(record):
    _object(record, ("format", "request", "after", "attempt", "changed", "ask", "rows"), "refresh")
    _pin(record["request"])
    _pin(record["after"])
    _number(record["attempt"], "attempt")
    mask, ask, rows = record["changed"], record["ask"], record["rows"]
    if (
        record["format"] != _FORMAT
        or type(mask) is not int
        or not 0 <= mask < 65536
        or not isinstance(ask, list)
        or any(type(i) is not int or not 0 <= i < 16 or not mask & (1 << i) for i in ask)
        or ask != sorted(set(ask))
        or not isinstance(rows, list)
        or len(rows) != len(ask)
    ):
        raise WireError("invalid refresh mask, selection or row count")


def pack_refresh(packet: dict) -> bytes:
    """Encode a PWR1 frame. A reuse bit replaces an entire previously disclosed row."""
    _shape(packet)
    ask = reuse = 0
    body = bytearray()
    for i, row in _selected(packet).items():
        ask |= 1 << i
        if row is None:
            reuse |= 1 << i
        else:
            body.extend(_pack_row(row))
    return (
        _HEADER.pack(
            b"PWR1",
            bytes.fromhex(packet["request"]),
            bytes.fromhex(packet["after"]),
            packet["attempt"],
            packet["changed"],
            ask,
            reuse,
        )
        + body
    )


def unpack_refresh(data: bytes) -> dict:
    """Enforce canonical structure. The exchange and observer seals are checked separately."""
    if not isinstance(data, bytes) or not _HEADER.size <= len(data) <= _MAX_WIRE:
        raise WireError("expected a complete PWR1 frame up to 16 KiB")
    magic, request, after, attempt, changed, ask, reuse = _HEADER.unpack_from(data)
    if magic != b"PWR1" or ask & ~changed or reuse & ~ask:
        raise WireError("invalid PWR1 header or selection")
    indices = [i for i in range(16) if ask & (1 << i)]
    rows = iter(_read_rows(data[_HEADER.size :], (ask ^ reuse).bit_count()))
    packet = dict(
        format=_FORMAT,
        request=request.hex(),
        after=after.hex(),
        attempt=attempt,
        changed=changed,
        ask=indices,
        rows=[None if reuse & (1 << i) else next(rows) for i in indices],
    )
    if pack_refresh(packet) != data:
        raise WireError("expected canonical PWR1 encoding")
    return packet


def _expand(a, original, old, packet):
    cache = _selected(original, old)
    reused, rows = [], []
    for i, row in _selected(packet).items():
        if row is None:
            if i not in cache:
                raise WireError("no earlier observation at the selected index")
            reused.append(i)
            row = cache[i]
        elif i in cache and row == cache[i]:
            raise WireError("use a reference for an identical earlier observation")
        rows.append(row)
    fresh = dict(
        format=_WITNESS,
        after=packet["after"],
        attempt=packet["attempt"],
        changed=packet["changed"],
        rows=rows,
    )
    key, claim, ask = original["case"], original["claim"], packet["ask"]
    question = dict(
        format=_REQUEST,
        case=key,
        claim=claim,
        ask=ask,
        seal=_seal(key, a, claim, ask, fresh),
    )
    fresh["request"] = _hash(question)
    return question, fresh, reused


def _visible(baseline, question, witness):
    # None is hidden. A missing job is an actual [None, "missing", None] row.
    visible = _selected(question, witness)
    return [
        visible.get(i) if witness["changed"] & (1 << i) else row for i, row in enumerate(baseline)
    ]


def _continuity(a, original, old, question, fresh):
    """Reject contradictions visible across B and C even if both proofs are well formed."""
    if fresh["after"] in (a["fingerprint"], old["after"]) or fresh["attempt"] < old["attempt"]:
        raise WireError("expected a distinct successor in attempt order")
    baseline = [_raw(a["jobs"][k]) for k in sorted(a["jobs"])]
    b = _visible(baseline, original, old)
    c = _visible(baseline, question, fresh)
    ids = {row[0]: i for i, row in enumerate(b) if row and row[0] is not None}
    rerun = fresh["attempt"] != old["attempt"]
    dropped = old["changed"] & ~fresh["changed"]
    for i, (previous, current) in enumerate(zip(b, c, strict=True)):
        if current and current[0] in ids and (rerun or ids[current[0]] != i):
            raise WireError("reused or moved job ID across observations")
        if rerun:
            continue
        # A changed job could return to its baseline only within the queued phases.
        if dropped & (1 << i) and _PHASE.get(baseline[i][1]) != 0:
            raise WireError("job reverted within attempt")
        if previous is None or current is None or previous[0] is None:
            continue
        if (
            previous[0] != current[0]
            or _PHASE[previous[1]] > _PHASE[current[1]]
            or (previous[1] == "completed" and previous != current)
        ):
            raise WireError("job regressed or changed identity within attempt")


def verify_refresh(
    a: dict,
    request: dict | str | bytes,
    reply: dict | str | bytes,
    packet: dict | str | bytes,
    *,
    case_id: str,
    claim: dict,
    expected: str,
    renewal: str,
    opened: str | None,
    latest: str | None | Callable[[], str | None],
) -> dict:
    """Check two linked exchanges and withhold the answer unless both reads match C.

    For live verification supply a trusted fingerprint read just before entry
    and a zero-argument reader as latest. Two recorded reads support offline
    replay. An explicit None at either point means the observer is unavailable.
    """
    if opened is not None:
        _pin(opened)
    original, old, update = _request(request), _wire(reply), _wire(packet)
    _shape(update)
    options = dict(case_id=case_id, claim=claim)
    # Historical comparison only. Never present this result as current.
    prior = verify_challenge(
        a, original, old, expected=expected, latest=old.get("after"), **options
    )
    if update["request"] != prior["request"]:
        raise WireError("refresh belongs to another request")
    question, fresh, reused = _expand(a, original, old, update)
    if _pin(renewal) != _renew(expected, question["seal"]):
        raise WireError("refresh differs from the independently pinned successor")
    result = verify_challenge(
        a, question, fresh, expected=question["seal"], latest=fresh["after"], **options
    )
    _continuity(a, original, old, question, fresh)
    closed = latest() if callable(latest) else latest
    if closed is not None:
        _pin(closed)
    outcome = result["outcome"]
    if opened is None or closed is None:
        outcome = "unavailable"
    elif opened != fresh["after"] or closed != fresh["after"]:
        outcome = "superseded"
    publish = outcome in ("agree", "correct")
    return dict(
        format="premisewire/recheck/1",
        case=case_id,
        request=prior["request"],
        after=fresh["after"],
        outcome=outcome,
        answer=result["answer"] if publish else None,
        differences=result["differences"] if publish else [],
        changed_fields=sorted(k for k, v in result["answer"].items() if v != prior["answer"][k])
        if publish
        else [],
        reused=reused if publish else [],
        exchange=dict(request=question, reply=fresh) if publish else None,
    )
