"""Offline controls for sensitivity to two readings of the same reports."""

from itertools import product

from premisewire import Policy

from . import checkers

_LIMIT = 256
_VERDICTS = {"supported", "refuted", "unknown", "conflict"}


def agreement(
    policy: Policy, reports: list[dict], first: list[str], second: list[str], goal: str
) -> dict:
    """Compare label unanimity, matching endpoint verdicts and all mixed readings.

    The mixed check varies each report independently. Its evaluated count and
    possible outcomes exclude the endpoint-only fallback above the limit.
    """
    if not len(reports) == len(first) == len(second):
        raise ValueError("expected one label per report in each reading")

    def checked(labels):
        prediction = checkers.replay(policy, reports, labels, goal)
        control = checkers.conventional(policy, reports, labels, goal)
        if prediction != control:
            raise RuntimeError(f"checker disagreement for {labels}: {prediction} vs {control}")
        return prediction

    choices = [(a,) if a == b else (a, b) for a, b in zip(first, second, strict=True)]
    combinations = 1 << sum(len(pair) == 2 for pair in choices)
    if combinations <= _LIMIT:
        # The first and last products are the original readings. Evaluate all
        # products even after encountering a split or an invalid withdrawal.
        outcomes = [checked(list(labels)) for labels in product(*choices)]
        left, right = outcomes[0], outcomes[-1]
    else:
        outcomes = []
        left, right = checked(first), checked(second)

    endpoints = left if left == right and left in _VERDICTS else "abstain"
    possible = sorted(set(outcomes))
    return {
        "strict": endpoints if combinations == 1 else "abstain",
        "endpoints": endpoints,
        "mixed": endpoints if len(possible) == 1 else "abstain",
        "combinations": combinations,
        "evaluated": len(outcomes),
        "possible": possible,
    }
