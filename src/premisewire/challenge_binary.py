"""Lossless PWQ1 and PWW1 encodings of challenge and witness JSON.

The packing layer checks structure. Use answer_challenge or verify_challenge
on decoded objects to bind them to an actual capture and trust anchor.
"""

from struct import Struct

from .challenge import (
    _MAX_WIRE,
    _REQUEST,
    _STATUSES,
    _WITNESS,
    _object,
    _pin,
    _request,
)
from .github import _number, _phase
from .model import WireError

_QUESTION = Struct(">4s32sHB")
_ANSWER = Struct(">4s32s32sQHB")
_JOB = Struct(">Q")
_INCOMPLETE = ("requested", "pending", "waiting", "queued", "in_progress")
_DECISIVE = ("success", "failure", "timed_out")


def _pack_row(row):
    if not isinstance(row, list) or len(row) != 3:
        raise WireError("expected job ID, status and conclusion")
    if row == [None, "missing", None]:
        return b"\x00"
    job, status, outcome = row
    ident = _JOB.pack(_number(job, "job ID"))
    if _phase(dict(status=status, conclusion=outcome)) != (status, outcome):
        raise WireError("noncanonical job conclusion")
    if status in _INCOMPLETE:
        return bytes([_INCOMPLETE.index(status) + 1]) + ident
    if outcome in _DECISIVE:
        return bytes([_DECISIVE.index(outcome) + 6]) + ident
    return bytes([len(outcome) + 8]) + ident + outcome.encode("ascii")


def _counts(mask, count):
    if type(mask) is not int or not 0 <= mask <= 65535 or count > mask.bit_count():
        raise WireError("invalid PWW1 change mask or row count")


def pack_challenge(record: dict) -> bytes:
    """Encode a request or reply. Message identities continue to hash canonical JSON."""
    if not isinstance(record, dict):
        raise WireError("expected a challenge or witness object")
    if record.get("format") == _REQUEST:
        r = _request(record)
        claim = r["claim"]
        flags = _STATUSES.index(claim["status"]) + 1 if "status" in claim else 0
        if "receipt_current" in claim:
            flags |= 4 if claim["receipt_current"] else 8
        mask = sum(1 << i for i in r["ask"])
        return _QUESTION.pack(b"PWQ1", bytes.fromhex(r["seal"]), mask, flags) + r["case"].encode(
            "ascii"
        )
    _object(record, ("format", "request", "after", "attempt", "changed", "rows"), "witness")
    rows = record["rows"]
    if record["format"] != _WITNESS or not isinstance(rows, list):
        raise WireError("expected a witness")
    _counts(record["changed"], len(rows))
    header = _ANSWER.pack(
        b"PWW1",
        bytes.fromhex(_pin(record["request"])),
        bytes.fromhex(_pin(record["after"])),
        _number(record["attempt"], "attempt"),
        record["changed"],
        len(rows),
    )
    return header + b"".join(_pack_row(row) for row in rows)


def _read_rows(data, count):
    pos = 0

    def take(size):
        nonlocal pos
        if pos + size > len(data):
            raise WireError("truncated packed job observation")
        pos += size
        return data[pos - size : pos]

    rows = []
    for _ in range(count):
        tag = take(1)[0]
        if tag == 0:
            rows.append([None, "missing", None])
            continue
        if tag > 72:
            raise WireError("unknown packed job tag")
        job = _JOB.unpack(take(_JOB.size))[0]
        if tag <= 5:
            rows.append([job, _INCOMPLETE[tag - 1], None])
        elif tag <= 8:
            rows.append([job, "completed", _DECISIVE[tag - 6]])
        else:
            try:
                outcome = take(tag - 8).decode("ascii")
            except UnicodeError as exc:
                raise WireError("expected ASCII job conclusion") from exc
            rows.append([job, "completed", outcome])
    if pos != len(data):
        raise WireError("trailing packed job bytes")
    return rows


def unpack_challenge(data: bytes) -> dict:
    """Reject truncated, overlong and alternative representations before replay."""
    if not isinstance(data, bytes) or len(data) > _MAX_WIRE:
        raise WireError("expected binary challenge data up to 16 KiB")
    if data.startswith(b"PWQ1") and len(data) > _QUESTION.size:
        _, seal, mask, flags = _QUESTION.unpack_from(data)
        if not 1 <= flags <= 11:
            raise WireError("invalid PWQ1 proposal bits")
        try:
            case = data[_QUESTION.size :].decode("ascii")
        except UnicodeError as exc:
            raise WireError("expected ASCII case ID") from exc
        claim = {}
        if flags & 3:
            claim["status"] = _STATUSES[(flags & 3) - 1]
        if flags & 12:
            claim["receipt_current"] = bool(flags & 4)
        return _request(
            dict(
                format=_REQUEST,
                case=case,
                claim=claim,
                seal=seal.hex(),
                ask=[i for i in range(16) if mask & (1 << i)],
            )
        )
    if not data.startswith(b"PWW1") or len(data) < _ANSWER.size:
        raise WireError("expected a complete PWQ1 or PWW1 header")
    _, key, pin, attempt, mask, count = _ANSWER.unpack_from(data)
    _counts(mask, count)
    rows = _read_rows(data[_ANSWER.size :], count)
    result = dict(
        format=_WITNESS,
        request=key.hex(),
        after=pin.hex(),
        attempt=attempt,
        changed=mask,
        rows=rows,
    )
    if pack_challenge(result) != data:
        raise WireError("expected canonical PWW1 encoding")
    return result
