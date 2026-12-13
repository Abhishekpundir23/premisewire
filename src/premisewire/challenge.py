"""Minimal raw job evidence for a disputed release verdict or citation.

A trusted observer sees both captures and pins a field-specific seal. The
receiver needs only the earlier capture, its proposal, that independent seal
and the latest capture fingerprint. Neither a seal nor a verified result
authorizes a release.
"""

import re

from .github import _PHASE, _number, _phase, _relation, _restore
from .model import WireError
from .protocol import NAME, _hash, canonical, decode

_REQUEST = "premisewire/challenge/1"
_WITNESS = "premisewire/witness/1"
_SEAL = "premisewire/challenge-seal/1"
_RESULT = "premisewire/resolution/1"
_FIELDS = ("receipt_current", "status")
_MAX_WIRE = 16384
_STATUSES = ("supported", "refuted", "unknown")


def _pin(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise WireError("expected a lowercase SHA-256 digest")
    return value


def _object(data, keys, label):
    if not isinstance(data, dict) or data.keys() != set(keys):
        raise WireError(f"invalid {label} fields")


def _wire(value):
    """Parse a canonical message once. In-process callers may also pass a dict."""
    if isinstance(value, dict):
        try:
            value = canonical(value)
        except (ValueError, TypeError, RecursionError) as exc:
            raise WireError("invalid challenge object") from exc
    if not isinstance(value, (str, bytes)) or len(value) > _MAX_WIRE:
        raise WireError("expected a challenge message up to 16 KiB")
    try:
        data = value.encode("utf-8") if isinstance(value, str) else value
    except UnicodeError as exc:
        raise WireError("invalid challenge text") from exc
    if len(data) > _MAX_WIRE:
        raise WireError("challenge exceeds 16 KiB")
    obj = decode(data)
    if not isinstance(obj, dict) or canonical(obj).encode() != data.removesuffix(b"\n"):
        raise WireError("expected a canonical challenge object")
    return obj


def _proposal(case_id, claim):
    if not isinstance(case_id, str) or not NAME.fullmatch(case_id):
        raise WireError("expected a lowercase case ID")
    if not isinstance(claim, dict) or not claim or not claim.keys() <= set(_FIELDS):
        raise WireError("claim needs a verdict, a receipt judgment or both")
    if "status" in claim and claim["status"] not in _STATUSES:
        raise WireError("invalid proposed verdict")
    if "receipt_current" in claim and type(claim["receipt_current"]) is not bool:
        raise WireError("expected boolean receipt_current")
    return {k: claim[k] for k in sorted(claim)}


def _raw(job):
    return [job["id"], job["status"], job["conclusion"]]


def _select(old, new, changed, fields, rerun):
    # Only unchanged jobs can be carried forward without questions.
    # Never infer an omitted job's state from why the planner omitted it.
    failed = [i for i in changed if new[i]["state"] == "refuted"]
    ask = []
    if "status" in fields and not any(
        job["state"] == "refuted" and i not in changed for i, job in enumerate(old)
    ):
        # One failure settles a conjunction. Otherwise any unopened
        # changed job might fail, even when the actual verdict is unknown.
        ask = failed[:1] or changed
    if "receipt_current" in fields and not rerun and not ask:
        # Completed jobs cannot change in one attempt. One new decisive
        # fact expires the receipt. Absence of new facts needs every row.
        decisive = [i for i in changed if new[i]["state"] != "unknown"]
        ask = decisive[:1] or changed
    return ask


def _seal(case_id, before, fields, ask, witness):
    return _hash(
        [
            _SEAL,
            case_id,
            before["fingerprint"],
            _hash(before["receipt"]),
            witness["after"],
            witness["attempt"],
            witness["changed"],
            sorted(fields),
            ask,
            witness["rows"],
        ]
    )


def _plan(before, after, case_id, fields):
    a, _ = _restore(before)
    b, _ = _restore(after)
    kind = _relation(a, b)
    old, new = list(a["jobs"].values()), list(b["jobs"].values())
    changed = [i for i, (x, y) in enumerate(zip(old, new, strict=True)) if x != y]
    ask = _select(old, new, changed, fields, kind == "rerun")
    witness = dict(
        after=b["fingerprint"],
        attempt=b["attempt"],
        changed=sum(1 << i for i in changed),
        rows=[_raw(new[i]) for i in ask],
    )
    return ask, witness, _seal(case_id, a, fields, ask, witness)


def challenge_seal(before: dict, after: dict, *, case_id: str, fields=_FIELDS) -> str:
    """Compute the trust anchor from independently held observations, before transport."""
    if (
        not isinstance(fields, (list, tuple))
        or not fields
        or any(k not in _FIELDS for k in fields)
        or len(set(fields)) != len(fields)
    ):
        raise WireError("expected distinct challenge fields")
    if not isinstance(case_id, str) or not NAME.fullmatch(case_id):
        raise WireError("expected a lowercase case ID")
    return _plan(before, after, case_id, fields)[2]


def plan_challenge(before: dict, after: dict, *, case_id: str, claim: dict) -> dict:
    """Plan a minimum set of job questions at the evidence holder."""
    proposed = _proposal(case_id, claim)
    ask, _, seal = _plan(before, after, case_id, proposed)
    return dict(format=_REQUEST, case=case_id, claim=proposed, seal=seal, ask=ask)


def _request(value):
    req = _wire(value)
    _object(req, ("format", "case", "claim", "seal", "ask"), "request")
    _pin(req["seal"])
    _proposal(req["case"], req["claim"])
    indices = req["ask"]
    if (
        req["format"] != _REQUEST
        or not isinstance(indices, list)
        or any(type(i) is not int or not 0 <= i < 16 for i in indices)
        or indices != sorted(set(indices))
    ):
        raise WireError("invalid challenge request or job order")
    return req


def answer_challenge(before: dict, after: dict, request: dict | str | bytes) -> dict:
    """Rebuild the request before disclosing any observation."""
    req = _request(request)
    ask, witness, seal = _plan(before, after, req["case"], req["claim"])
    if req["ask"] != ask or req["seal"] != seal:
        raise WireError("request differs from the pinned job selection")
    return dict(format=_WITNESS, request=_hash(req), **witness)


def _validate_row(row, prior, rerun, seen):
    if not isinstance(row, list) or len(row) != 3 or row == _raw(prior):
        raise WireError("expected one changed job observation")
    if row == [None, "missing", None] and rerun:
        return "unknown"
    job, status, outcome = row
    _number(job, "job ID")
    if job in seen:
        raise WireError("duplicate or reused job ID")
    seen.add(job)
    if _phase(dict(status=status, conclusion=outcome)) != (status, outcome):
        raise WireError("expected normalized job conclusion")
    if not rerun and prior["id"] is not None:
        if job != prior["id"] or _PHASE[status] < _PHASE[prior["status"]]:
            raise WireError("job changed identity or regressed")
    if outcome == "success":
        return "supported"
    return "refuted" if outcome in ("failure", "timed_out") else "unknown"


def _observed(before, ask, witness):
    old = list(before["jobs"].values())
    mask = witness["changed"]
    attempt = _number(witness["attempt"], "attempt")
    rows = witness["rows"]
    if type(mask) is not int or not 0 <= mask < (1 << len(old)):
        raise WireError("invalid change mask")
    if not isinstance(rows, list) or len(rows) != len(ask) or any(not mask & (1 << i) for i in ask):
        raise WireError("witness does not cover the requested jobs")
    if attempt < before["attempt"]:
        raise WireError("reversed attempts")
    rerun = attempt != before["attempt"]
    if (
        not rerun
        and before["run_status"] == "completed"
        and witness["after"] != before["fingerprint"]
    ):
        raise WireError("run changed after completion")
    same = witness["after"] == before["fingerprint"]
    if same and (rerun or mask):
        raise WireError("inconsistent replay")
    known = []
    seen = set()
    for i, prior in enumerate(old):
        if mask & (1 << i):
            if not rerun and prior["status"] == "completed":
                raise WireError("completed job changed within attempt")
            # In the same attempt even a hidden job retains its original ID.
            if prior["id"] is not None and (rerun or i not in ask):
                seen.add(prior["id"])
        else:
            if rerun and prior["status"] != "missing":
                raise WireError("new attempt retained a prior job")
            if prior["id"] is not None:
                seen.add(prior["id"])
            known.append(prior["state"])
    selected = [_validate_row(row, old[i], rerun, seen) for i, row in zip(ask, rows, strict=True)]
    return known, selected, mask.bit_count(), rerun


def _infer(fields, known, selected, total, rerun):
    """Check sufficiency without using the omitted rows or their selection order."""
    complete = len(selected) == total
    result = {}
    if "status" in fields:
        if "refuted" in known or "refuted" in selected:
            result["status"] = "refuted"
        elif not complete:
            return None
        else:
            result["status"] = "unknown" if "unknown" in known + selected else "supported"
    if "receipt_current" in fields:
        if rerun or any(s != "unknown" for s in selected):
            result["receipt_current"] = False
        elif not complete:
            return None
        else:
            result["receipt_current"] = True
    return result


def verify_challenge(
    before: dict,
    request: dict | str | bytes,
    reply: dict | str | bytes,
    *,
    case_id: str,
    claim: dict,
    expected: str,
    latest: str | None,
) -> dict:
    """Resolve the local proposal without the later capture, withholding stale answers."""
    proposed = _proposal(case_id, claim)
    req = _request(request)
    witness = _wire(reply)
    _object(witness, ("format", "request", "after", "attempt", "changed", "rows"), "witness")
    _pin(witness["after"])
    if latest is not None:
        _pin(latest)
    if req["case"] != case_id or req["claim"] != proposed or _pin(expected) != req["seal"]:
        raise WireError("challenge differs from the expected case, proposal or seal")
    key = _hash(req)
    if witness["format"] != _WITNESS or witness["request"] != key:
        raise WireError("witness is for a different request")
    prior, _ = _restore(before)
    if _seal(case_id, prior, proposed, req["ask"], witness) != expected:
        raise WireError("witness differs from the trusted seal")
    known, selected, total, rerun = _observed(prior, req["ask"], witness)
    answer = _infer(proposed, known, selected, total, rerun)
    if answer is None:
        raise WireError("insufficient evidence for requested fields")
    for i in range(len(selected)):
        if _infer(proposed, known, selected[:i] + selected[i + 1 :], total, rerun) is not None:
            raise WireError("redundant job observation")
    differences = []
    if latest != witness["after"]:
        outcome = "unavailable" if latest is None else "superseded"
        answer = None
    else:
        differences = sorted(k for k in proposed if proposed[k] != answer[k])
        outcome = "correct" if differences else "agree"
    return dict(
        format=_RESULT,
        case=case_id,
        request=key,
        outcome=outcome,
        answer=answer,
        differences=differences,
    )


def challenge_disagreement(
    frozen: dict, design: dict, *, expected: str, responses: list[dict], case_id: str, side: str
) -> dict:
    """Challenge just the fields that two final trial responses disagree on.

    Reconstruct the allocation and final answers from the original files.
    No participant identities, times, reference labels or peer answers go on the wire.
    """
    from .pilot import _validated
    from .trial import trial_report

    if side not in ("manual", "assisted"):
        raise WireError("expected manual or assisted proposal")
    if not isinstance(responses, list) or len(responses) != 2:
        raise WireError("expected both trial response files")
    report = trial_report(frozen, design, expected=expected, responses=responses)
    row = next((r for r in report["rows"] if r["id"] == case_id), None)
    if row is None:
        raise WireError("expected an eligible trial case in this design")
    if not row["conflict"]:
        raise WireError("expected two complete answers that disagree")
    claim = {k: row[side][k] for k in _FIELDS if row["manual"][k] != row["assisted"][k]}
    pilot = _validated(frozen, report["pilot"])
    case = next(c for c in pilot["plan"]["cases"] if c["id"] == case_id)
    return plan_challenge(case["before"], case["after"], case_id=case_id, claim=claim)
