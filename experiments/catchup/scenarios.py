"""Build an offline window from an enrolled decision and its ordered successors."""

from copy import deepcopy
from dataclasses import replace

from ..ledger.scenarios import Step


def batch(steps) -> Step:
    """Leave the current grant at the top level and keep earlier decisions as data."""
    if len(steps) < 3:
        raise ValueError("expected a baseline, missed decisions and the current decision")
    final = steps[-1]
    history = []
    for step in steps[1:-1]:
        approval = step.host["approval"]
        history.append(
            dict(
                epoch=approval["epoch"],
                expected=approval["expected"],
                revision=len(step.feed["samples"]),
                table=approval["table"],
                previous=step.host["previous"],
            )
        )
    return replace(
        final,
        host=deepcopy(dict(final.host, history=history)),
        stamp=b"".join(step.stamp for step in steps[1:]),
    )
