"""Verify both readers, scripted display costs and two model-free selectors."""

import premisewire as pw

from .design import fingerprint, schedule
from .replay import replay
from .score import rule, script


def check():
    cases, peer = replay(peer=True)
    return dict(
        study=fingerprint(),
        peer=peer,
        rankings=len(schedule(cases)),
        reordered=sum(c.full.labels != c.order for c in cases),
        shifted=sum(
            name != c.full.labels[i] for c in cases for i, name in enumerate(c.first.labels)
        ),
        informed=script(cases, False),
        cautious=script(cases, True),
        exact=rule(cases, "exact"),
        overlap=rule(cases, "overlap"),
    )


if __name__ == "__main__":
    print(pw.canonical(check()))
