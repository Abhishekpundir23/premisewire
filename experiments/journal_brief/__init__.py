"""Read exactly the same histories and messages in independent Python and Node readers."""

from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import canonical, decision_brief, verify_brief
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from .cases import cases


def _variants(report):
    text = canonical(report)
    yield text + "\n"
    yield text[:-1]
    yield text.replace("{", '{"goal":null,', 1)
    yield canonical(dict(report, steps=True))
    yield canonical(dict(report, outcome="steady" if report["outcome"] != "steady" else "changed"))
    yield canonical(dict(report, gaps=[] if report["gaps"] else [1]))
    yield canonical(dict(report, receipt="0" * 64))
    if report["changes"]:
        first, *rest = report["changes"]
        yield canonical(dict(report, changes=rest))
        yield canonical(dict(report, changes=[dict(first, added=["other:1"]), *rest]))
        yield canonical(dict(report, changes=[dict(first, at=first["at"] + 1), *rest]))
    if len(report["changes"]) > 1:
        yield canonical(dict(report, changes=report["changes"][::-1]))


def exchange(policy, opening, end, goal, *, faults=True):
    context = dict(since=opening.pin, target=end.pin)
    data = decision_brief(end, goal, **context)
    report = verify_brief(data, end, goal, **context)
    require(canonical(report).encode() == data, "noncanonical brief")
    invalid = list(_variants(report)) if faults else []
    for item in invalid:
        reject(verify_brief, item.encode(), end, goal, **context)
    reject(verify_brief, data, end, goal, since=opening.pin, target="0" * 64)
    reject(verify_brief, data, end, goal, since="0" * 64, target=end.pin)
    row = dict(
        policy=asdict(policy),
        receiver=end.receiver,
        goal=goal,
        journal=end.update().hex(),
        packet=data.decode(),
        invalid=invalid,
        **context,
    )
    return row, report


def peers(rows):
    worker = Path(__file__).with_name("peer.mjs")
    result = run(
        ["node", str(worker)], input=canonical(rows).encode(), capture_output=True, timeout=90
    )
    if result.returncode:
        raise ValueError(result.stderr[:1500].decode(errors="replace"))
    for row, response in zip(rows, decode(result.stdout), strict=True):
        require(
            response == dict(packet=row["packet"], refused=len(row["invalid"]) + 2),
            "peer disagreed",
        )


def study():
    rows = []
    outcomes = Counter()
    totals = Counter()
    for c in cases():
        row, report = exchange(c.policy, c.opening, c.end, c.goal)
        require({k: report[k] for k in c.expected} == c.expected, "trusted template differs")
        rows.append(row)
        outcomes[report["outcome"]] += 1
        totals.update(
            histories=1,
            template_matches=1,
            refusals=len(row["invalid"]) + 2,
            packet_bytes=len(row["packet"].encode()),
            inline_bytes=len(c.end.update(c.opening.pin)),
            endpoint_misses=int(
                report["before"] == report["after"] and report["outcome"] != "steady"
            ),
        )
    peers(rows)
    return dict(
        **totals, outcomes=dict(outcomes), digest=sha256(canonical(rows).encode()).hexdigest()
    )
