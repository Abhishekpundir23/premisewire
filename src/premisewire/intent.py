"""Combine independent judgments into a proposal for an existing scope host."""

from .model import WireError
from .scope import scope_request

QUESTIONS = ("status", "receipt", "clarify")
JUDGMENTS = ("yes", "no", "unsure")


def select_scope(judgments: dict[str, str]) -> str:
    """Require positive field requests and a negative ambiguity judgment."""
    if type(judgments) is not dict or judgments.keys() != set(QUESTIONS):
        raise WireError("expected exactly status, receipt and clarify judgments")
    answers = tuple(judgments[k] for k in QUESTIONS)
    if any(type(answer) is not str or answer not in JUDGMENTS for answer in answers):
        raise WireError("expected yes, no or unsure for each judgment")
    if "unsure" in answers or answers[2] != "no":
        return "clarify"
    match answers[:2]:
        case ("yes", "yes"):
            return "both"
        case ("yes", "no"):
            return "status"
        case ("no", "yes"):
            return "receipt"
        case _:
            return "clarify"


def propose_scope(case_id: str, baseline: str, judgments: dict[str, str]) -> dict:
    """No evidence or authority is conveyed by a proposal."""
    return scope_request(case_id, baseline, select_scope(judgments))
