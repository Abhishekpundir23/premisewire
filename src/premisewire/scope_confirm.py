"""Match a proposed read to an independently confirmed choice before loading evidence."""

from collections.abc import Callable

from .model import WireError
from .scope import _parse, resolve_scope, scope_request


def resolve_confirmed_scope(
    request: dict | str | bytes,
    *,
    confirmed: str,
    case_id: str,
    baseline: str,
    grant: str,
    load: Callable[[], tuple[dict, dict]],
    latest: Callable[[], str | None],
) -> dict:
    """Require exact agreement. A confirmed operation cannot enlarge the host grant."""
    approved = scope_request(case_id, baseline, confirmed)
    if _parse(request, case_id, baseline) != approved:
        raise WireError("selection differs from the independently confirmed operation")
    return resolve_scope(
        approved,
        case_id=case_id,
        baseline=baseline,
        grant=grant,
        load=load,
        latest=latest,
    )
