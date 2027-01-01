"""Recheck the short questions, the full replies, and deterministic selectors."""

import premisewire as pw

from .design import fingerprint, schedule
from .replay import replay
from .score import metric, rule, script


def check():
    cases, peer = replay(peer=True)
    return dict(
        study=fingerprint(),
        peer=peer,
        screens=len(cases),
        rankings=len(schedule(cases)),
        partial=sum(c.focus.more for c in cases),
        headings=sum(bool(c.focus.heading) for c in cases),
        full=metric(cases, [(c.target, c.full, False) for c in cases]),
        informed=script(cases),
        inspect=script(cases, inspect=True),
        exact=rule(cases, "exact"),
        overlap=rule(cases, "overlap"),
    )


if __name__ == "__main__":
    print(pw.canonical(check()))
