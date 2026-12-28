"""Replay all edits and verify both readers without loading a model."""

from collections import Counter

import premisewire as pw

from .cases import cases
from .design import fingerprint
from .replay import replay
from .score import outcomes


def study():
    histories = cases()
    results = replay(histories)
    return dict(
        study=fingerprint(),
        cases=len(histories),
        statuses=dict(Counter(results)),
        dictionary=outcomes(histories, [c.reference() for c in histories]),
        checked=outcomes(histories, results),
    )


if __name__ == "__main__":
    print(pw.canonical(study()))
