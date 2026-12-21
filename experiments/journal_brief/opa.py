"""Test the release decision fields against a history-aware application policy in OPA 1.23.3.

Run from a checkout with python -m experiments.journal_brief.opa /path/to/opa.
Both applications start with the same already trusted history. No claims about
policy validation, provenance checks or performance of either implementation.
"""

import json
import subprocess
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from premisewire import Journal, canonical, decision_brief, verify_brief

from .cases import cases, template

POLICY = Path(__file__).with_name("brief_release.rego")


def schedules(c):
    # Only repartition complete saves. Never manufacture an event ordering within a save.
    prefix = c.opening.boundaries
    groups = c.end.boundaries[len(prefix) :]
    for mask in range(1 << (len(groups) - 1)):
        chunks = []
        for i, group in enumerate(groups):
            if i == 0 or (mask & (1 << (i - 1))):
                chunks.append([])
            chunks[-1].extend(group["events"])
        for gap in range(len(chunks) + 1):
            new = [
                dict(kind="gap" if i == gap else "commit", events=ids)
                for i, ids in enumerate(chunks, 1)
            ]
            yield Journal(c.policy, c.end.receiver, c.end.events, boundaries=[*prefix, *new])


def raw(c, end):
    def event(e):
        return {"id": e.id, "kind": e.kind, "value": e.value}

    index = {e.id: event(e) for e in end.events}
    rows = [dict(kind="opening", events=[event(e) for e in c.opening.events])]
    for group in end.boundaries[len(c.opening.boundaries) :]:
        rows.append(dict(kind=group["kind"], events=[index[k] for k in group["events"]]))
    return dict(desk=end.receiver, rows=rows)


def compare(opa, cohort):
    inputs, reference = [], []
    counts = Counter()
    for c, end in cohort:
        doc = raw(c, end)
        expected = template(c.opening, end)
        ctx = dict(since=c.opening.pin, target=end.pin)
        msg = decision_brief(end, c.goal, **ctx)
        verified = verify_brief(msg, end, c.goal, **ctx)
        assert canonical({k: verified[k] for k in expected}) == canonical(expected)
        counts.update(
            histories=1,
            saved_steps=len(doc["rows"]) - 1,
            with_gap=bool(expected["gaps"]),
            equal_endpoints=expected["after"] == expected["before"],
            shortcut_misses=expected["before"] == expected["after"]
            and expected["outcome"] != "steady",
            **{expected["outcome"]: 1},
        )
        inputs.append(doc)
        reference.append(expected)
    assert len(set(map(canonical, inputs))) == len(inputs)
    p = subprocess.run(
        [
            opa,
            "eval",
            "--strict",
            "--strict-builtin-errors",
            "--fail",
            "--stdin-input",
            "--data",
            POLICY,
            "--format",
            "raw",
            "data.release_review.reports",
        ],
        input=canonical(inputs).encode(),
        capture_output=True,
        timeout=75,
    )
    if p.returncode or p.stderr:
        raise RuntimeError((p.returncode, p.stderr[:600], p.stdout[:600]))
    returned = json.loads(p.stdout)
    assert len(returned) == len(reference), (len(returned), len(reference))
    for i, (actual, expected) in enumerate(zip(returned, reference, strict=True)):
        assert canonical(actual) == canonical(expected), (i, actual, expected)
        counts.update(opa_matches=1, brief_matches=1)
    return {**counts, "digest": sha256(canonical([inputs, returned]).encode()).hexdigest()}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m experiments.journal_brief.opa /path/to/opa")
    opa = Path(sys.argv[1]).resolve()
    version = subprocess.check_output([opa, "version"], text=True).splitlines()[0].split()[-1]
    assert version == "1.23.3"
    fixed = [(c, c.end) for c in cases()]
    known = {canonical(raw(c, j)) for c, j in fixed}
    regrouped = []
    for c, _ in fixed:
        if c.name.endswith("_replaced_returned"):
            for j in schedules(c):
                if canonical(raw(c, j)) not in known:
                    regrouped.append((c, j))
    assert len(fixed) == 24 and len(regrouped) == 552
    print(
        canonical(
            dict(
                opa=version,
                policy_sha256=sha256(POLICY.read_bytes()).hexdigest(),
                fields=sorted(fixed[0][0].expected),
                original=compare(opa, fixed),
                regrouped=compare(opa, regrouped),
            )
        )
    )
