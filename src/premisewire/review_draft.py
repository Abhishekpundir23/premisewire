"""Optional model boundary for a reference array with insignificant JSON whitespace."""

import re

from .model import WireError
from .protocol import canonical, decode
from .review_refs import MAX_DRAFT, MAX_SLOTS, resolve_review_refs

_TOKEN = re.compile(r"r1\.[A-Za-z0-9_-]{43}")


def _parse(draft: str | bytes, *, model_json: bool) -> tuple[list[str], bytes]:
    if type(draft) not in (str, bytes) or len(draft) > MAX_DRAFT:
        raise WireError(f"expected at most {MAX_DRAFT} bytes of model output")
    try:
        data = draft.encode("ascii") if isinstance(draft, str) else draft
        refs = decode(data)
    except (UnicodeError, WireError):
        raise WireError("expected a JSON array of review references") from None
    if (
        type(refs) is not list
        or not 1 <= len(refs) <= MAX_SLOTS
        or any(type(ref) is not str or not _TOKEN.fullmatch(ref) for ref in refs)
    ):
        raise WireError("expected a JSON array of review references")
    # Validate every string before removing whitespace. Reject escape
    # spellings even if a JSON decoder would map them to a known token.
    wire = canonical(refs).encode()
    if wire != data.translate(None, b" \r\n\t"):
        raise WireError("expected literal review references")
    if not model_json and data.removesuffix(b"\n") != wire:
        raise WireError("expected a canonical reference draft")
    return refs, wire


def _compact(draft: str | bytes) -> bytes:
    return _parse(draft, model_json=True)[1]


def resolve_model_refs(draft: str | bytes, slots: list[dict], **host) -> list[dict]:
    """Accept extra JSON spacing from a model, then enforce the exact reference contract."""
    return resolve_review_refs(_compact(draft), slots, **host)
