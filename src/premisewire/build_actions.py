"""Read-only choices for a saved build comparison under current authority."""

from collections.abc import Callable
from pathlib import Path

from .build_followup import _packet
from .build_refresh import _digest
from .build_reopen import refresh_build_followup
from .build_reopen_journals import refresh_build_followup_journals
from .model import WireError
from .protocol import _hash, canonical, decode

_FORMAT = "premisewire/build-action-menu/1"
_ACTIONS = ("keep", "replace", "first", "plan", "hold", "read")
_STATUS = ("current", "replaced", "replan", "withdrawn", "recaptured", "unavailable", "changed")
_EVIDENCE = ("same", "different", "uncertain")
_RELATION = (None, "before", "together", "after")


def _options(rotation):
    if type(rotation) is not int or not 0 <= rotation < len(_ACTIONS):
        raise WireError("expected a menu rotation from 0 through 5")
    return list(_ACTIONS[rotation:] + _ACTIONS[:rotation])


def _menu(options, answer, expected, refresh):
    saved = decode(answer)["updated"]
    first, second = refresh["first"], refresh["current"]
    latest = second or first
    return dict(
        format=_FORMAT,
        refresh=_hash(refresh),
        facts=dict(
            jobs=len(expected["required"]),
            verdict=saved["verdict"],
            saved=saved["evidence"],
            status=refresh["status"],
            first=first and first["answer"],
            second=second and second["answer"],
            evidence=latest and latest["updated"]["evidence"],
        ),
        options=options,
    )


def build_action_menu(
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
    next_lookup: Callable[[dict], dict],
    rotation: int = 0,
) -> dict:
    """Refresh both dependent answers and present a host-selected option order."""
    options = _options(rotation)
    refresh = refresh_build_followup(
        answer,
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        lookup=lookup,
        next_lookup=next_lookup,
    )
    return _menu(options, answer, expected, refresh)


def build_action_menu_journals(
    journal: str | Path,
    next_journal: str | Path,
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    rotation: int = 0,
) -> dict:
    """Build a menu using the host's live SQLite journals."""
    options = _options(rotation)
    refresh = refresh_build_followup_journals(
        journal,
        next_journal,
        answer,
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
    )
    return _menu(options, answer, expected, refresh)


def _validate(data, rotation):
    options = _options(rotation)
    _packet(data)
    menu = decode(data)
    if (
        type(menu) is not dict
        or menu.keys() != {"format", "refresh", "facts", "options"}
        or menu["format"] != _FORMAT
        or not _digest(menu["refresh"])
        or menu["options"] != options
        or canonical(menu).encode() != data
    ):
        raise WireError("expected a canonical action menu in the host's order")
    facts = menu["facts"]
    if (
        type(facts) is not dict
        or facts.keys() != {"jobs", "verdict", "saved", "status", "first", "second", "evidence"}
        or type(facts["jobs"]) is not int
        or not 1 <= facts["jobs"] <= 16
        or facts["verdict"] not in ("same", "different")
        or facts["saved"] not in _EVIDENCE
        or facts["status"] not in _STATUS
        or facts["first"] not in _RELATION
        or facts["second"] not in _RELATION
        or facts["evidence"] not in (*_EVIDENCE, None)
    ):
        raise WireError("expected valid build action facts")


def _verify(build, data, args, rotation, kwargs):
    _validate(data, rotation)
    fresh = build(*args, rotation=rotation, **kwargs)
    if canonical(fresh).encode() != data:
        raise WireError("action menu differs from current checks")
    return fresh


def verify_build_action_menu(data: bytes, *args, rotation: int = 0, **kwargs) -> dict:
    """Check the exact menu bytes using fresh build_action_menu inputs."""
    return _verify(build_action_menu, data, args, rotation, kwargs)


def _decision(menu):
    facts = menu["facts"]
    status = facts["status"]
    action = "hold"
    if status == "current":
        action = "keep"
    elif status == "replaced":
        action = "replace"
    elif status == "replan" and facts["first"] is not None:
        action = "plan" if facts["evidence"] == "uncertain" else "first"
    return dict(format="premisewire/build-action/1", menu=_hash(menu), action=action)


def recommend_build_action(data: bytes, *args, rotation: int = 0, **kwargs) -> dict:
    """Select advice locally from freshly verified facts, without a proposal."""
    return _decision(verify_build_action_menu(data, *args, rotation=rotation, **kwargs))


def recommend_build_action_journals(data: bytes, *args, rotation: int = 0, **kwargs) -> dict:
    """Select advice locally with fresh build_action_menu_journals inputs."""
    return _decision(_verify(build_action_menu_journals, data, args, rotation, kwargs))


def _proposal(proposal, rotation):
    if type(proposal) is not str or len(proposal) != 1 or proposal not in "ABCDEF":
        return None
    return _options(rotation)[ord(proposal) - ord("A")]


def _check(build, data, proposal, args, rotation, kwargs):
    choice = _proposal(proposal, rotation)
    if choice is None:
        raise WireError("expected one letter A through F")
    if choice == "read":
        raise WireError("a saved plan cannot authorize another archive read")
    result = _decision(_verify(build, data, args, rotation, kwargs))
    if choice != result["action"]:
        raise WireError("proposal differs from the checked next step")
    return result


def check_build_action(data: bytes, proposal: str, *args, rotation: int = 0, **kwargs) -> dict:
    """Check one letter against fresh build_action_menu inputs. Never execute it."""
    return _check(build_action_menu, data, proposal, args, rotation, kwargs)


def check_build_action_journals(
    data: bytes, proposal: str, *args, rotation: int = 0, **kwargs
) -> dict:
    """Check one letter using the host's current journals. Never execute it."""
    return _check(build_action_menu_journals, data, proposal, args, rotation, kwargs)
