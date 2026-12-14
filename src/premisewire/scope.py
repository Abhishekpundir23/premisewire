"""A small, host-authorized read over a pair of release observations.

An agent chooses a field set. Only the host chooses the subject, baseline
and grant. The response is a projection, never a transport for raw evidence.
"""

from collections.abc import Callable
from inspect import isasyncgenfunction, iscoroutinefunction, isgeneratorfunction

from .challenge import _pin
from .github import _relation, _restore
from .model import WireError
from .protocol import NAME, _hash, canonical, decode

MAX_REQUEST = 1024
_FIELDS = {
    "status": ("status",),
    "receipt": ("receipt_current",),
    "both": ("receipt_current", "status"),
}
SELECTIONS = (*_FIELDS, "clarify")
GRANTS = (*_FIELDS, "none")


def _subject(case_id, baseline):
    if not isinstance(case_id, str) or not NAME.fullmatch(case_id):
        raise WireError("expected a lowercase case ID")
    _pin(baseline)


def scope_request(case_id: str, baseline: str, select: str) -> dict:
    """Bind the agent's requested fields to one case and one original receipt."""
    _subject(case_id, baseline)
    if not isinstance(select, str) or select not in SELECTIONS:
        raise WireError("select status, receipt, both or clarify")
    return dict(format="premisewire/scope/1", case=case_id, baseline=baseline, select=select)


def _parse(request, case_id, baseline):
    if isinstance(request, dict):
        try:
            request = canonical(request)
        except (TypeError, ValueError, RecursionError) as exc:
            raise WireError("invalid scope request") from exc
    if not isinstance(request, str | bytes) or len(request) > MAX_REQUEST:
        raise WireError("expected a scope request up to 1024 bytes")
    try:
        data = request.encode() if isinstance(request, str) else request
    except UnicodeError as exc:
        raise WireError("invalid scope text") from exc
    if len(data) > MAX_REQUEST:
        raise WireError("scope request too large")
    obj = decode(data)
    if not isinstance(obj, dict):
        raise WireError("expected a scope object")
    expected = scope_request(case_id, baseline, obj.get("select"))
    if canonical(expected).encode() != data.removesuffix(b"\n"):
        raise WireError("request differs from canonical scope, case or baseline")
    return expected


def _reader(fn):
    if not callable(fn):
        return False
    return not any(
        test(candidate)
        for candidate in (fn, fn.__call__)
        for test in (iscoroutinefunction, isasyncgenfunction, isgeneratorfunction)
    )


def resolve_scope(
    request: dict | str | bytes,
    *,
    case_id: str,
    baseline: str,
    grant: str,
    load: Callable[[], tuple[dict, dict]],
    latest: Callable[[], str | None],
) -> dict:
    """Return only the authorized answer. A partial grant never narrows a request.

    The caller supplies trusted synchronous readers. Nothing is loaded for a
    refusal or clarification. The final read is the freshness boundary.
    """
    if not isinstance(grant, str) or grant not in GRANTS:
        raise WireError("expected an explicit host grant")
    if not _reader(load) or not _reader(latest):
        raise WireError("expected evidence and freshness readers")
    message = _parse(request, case_id, baseline)
    select = message["select"]

    def result(outcome, answer=None):
        return dict(
            format="premisewire/scope-result/1",
            case=case_id,
            request=_hash(message),
            outcome=outcome,
            answer=answer,
        )

    if select == "clarify":
        return result("clarify")
    if grant not in (select, "both"):
        return result("denied")

    pair = load()
    if not isinstance(pair, tuple | list) or len(pair) != 2:
        raise WireError("expected an ordered pair of captures")
    a, _ = _restore(pair[0])
    if a["fingerprint"] != baseline:
        raise WireError("loaded the wrong baseline")
    b, _ = _restore(pair[1])
    _relation(a, b)
    resolved = dict(status=b["status"], receipt_current=a["receipt"] == b["receipt"])
    head = latest()
    if head is None:
        return result("unavailable")
    if _pin(head) != b["fingerprint"]:
        return result("superseded")
    return result("answered", {k: resolved[k] for k in _FIELDS[select]})
