"""Explain blocked review choices without passing on untrusted text or retired facts."""

from .build_actions import (
    _decision,
    _proposal,
    _validate,
    build_action_menu,
    build_action_menu_journals,
)
from .build_refresh import _digest
from .model import WireError
from .protocol import _hash, canonical, decode

_FORMAT = "premisewire/build-refusal/1"
_DETAIL = {"keep": "unchanged", "replace": "superseded", "first": "settled", "plan": "dependent"}
_NEXT = {"invalid": "retry", "forbidden": "stop", "refresh": "review"}
_NEXT.update({reason: action for action, reason in _DETAIL.items()})
_TEXT = {
    "invalid": "Choose one letter from A through F. Submit it with the displayed menu.",
    "forbidden": "A saved plan cannot authorize an archive read. Stop and request separate permission.",
    "refresh": "This review cannot support a finding. Withhold the comparison and start a fresh review.",
    "unchanged": "Both answers are still current. Keep the checked comparison, including any uncertainty.",
    "superseded": "The saved second answer has changed. Use the replacement, including any uncertainty.",
    "settled": "The revised first answer settles the comparison. Use it alone and retire the old plan.",
    "dependent": "The first answer changed and the comparison is still open. Prepare a new question and seek permission.",
}


def _report(reason):
    return {"format": _FORMAT, "reason": reason, "next": _NEXT[reason]}


def _explain(build, data, proposal, args, rotation, kwargs):
    _validate(data, rotation)
    choice = _proposal(proposal, rotation)
    if choice is None:
        return _report("invalid")
    if choice == "read":
        return _report("forbidden")

    # Never derive guidance from the menu supplied for comparison. A newer
    # approval with identical visible fields still retires the original menu.
    current = build(*args, rotation=rotation, **kwargs)
    if canonical(current).encode() != data:
        return _report("refresh")
    checked = _decision(current)
    action = checked["action"]
    if choice == action:
        raise WireError("the proposed choice is already supported")
    if action == "hold":
        return _report("refresh")
    # Only detailed packets carry a context link. Generic reasons deliberately
    # have identical bytes across unrelated reviews.
    binding = _hash(dict(menu=checked["menu"], proposal=proposal))
    return dict(_report(_DETAIL[action]), binding=binding)


def _validate_report(report):
    if type(report) is not bytes or not 0 < len(report) <= 1024:
        raise WireError("expected a refusal packet of at most 1024 bytes")
    obj = decode(report)
    reason = obj.get("reason") if type(obj) is dict else None
    if type(reason) is not str or reason not in _NEXT:
        raise WireError("expected a known refusal reason")
    expected = _report(reason)
    if reason in _DETAIL.values():
        if not _digest(obj.get("binding")):
            raise WireError("expected a refusal binding")
        expected["binding"] = obj["binding"]
    if canonical(expected).encode() != report:
        raise WireError("expected an exact refusal packet")


def _verify(build, report, data, proposal, args, rotation, kwargs):
    _validate_report(report)
    fresh = _explain(build, data, proposal, args, rotation, kwargs)
    if canonical(fresh).encode() != report:
        raise WireError("refusal differs from current checks")
    return _TEXT[fresh["reason"]]


def explain_build_refusal(
    data: bytes, proposal: object, *args, rotation: int = 0, **kwargs
) -> dict:
    """Explain a blocked proposal using the host's menu bytes and build_action_menu inputs."""
    return _explain(build_action_menu, data, proposal, args, rotation, kwargs)


def verify_build_refusal(
    report: bytes, data: bytes, proposal: object, *args, rotation: int = 0, **kwargs
) -> str:
    """Recompute a refusal under current authority and return only locally rendered guidance."""
    return _verify(build_action_menu, report, data, proposal, args, rotation, kwargs)


def explain_build_refusal_journals(
    data: bytes, proposal: object, *args, rotation: int = 0, **kwargs
) -> dict:
    """Explain a blocked proposal using build_action_menu_journals inputs."""
    return _explain(build_action_menu_journals, data, proposal, args, rotation, kwargs)


def verify_build_refusal_journals(
    report: bytes, data: bytes, proposal: object, *args, rotation: int = 0, **kwargs
) -> str:
    """Check the packet against live SQLite journals before showing any guidance."""
    return _verify(build_action_menu_journals, report, data, proposal, args, rotation, kwargs)
