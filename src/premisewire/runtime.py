"""Validated query entry point."""

from collections.abc import Iterable

from .engine import evaluate as reason
from .model import Event, Policy
from .protocol import digest


def evaluate(policy: Policy, events: Iterable[Event], goal: str) -> dict:
    """Check the history before delegating to the reasoning kernel."""
    events = tuple(events)
    digest(policy, events)
    return reason(policy, events, goal)
