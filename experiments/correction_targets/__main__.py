"""Replay every correction choice and deliberate invalid reference across Python and Node."""

from collections import Counter
from dataclasses import asdict
from pathlib import Path
from subprocess import run

import premisewire as pw
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from .language import stamp, trials


def conversation(t, blocked):
    active = {e.id for e in t.active if e.agent == t.writer}
    proposals = []

    def block(target, reason):
        reject(t.check, target)
        blocked[reason] += 1
        proposals.append(dict(target=target, packet=None))

    for target in t.options:
        if target is not None and target not in active:
            block(target, "withdrawn" if target.startswith(t.writer + ":") else "foreign")
            continue
        expected = dict(
            format="premisewire/correction-target/1",
            context=stamp([t.journal.pin, t.writer, 1, t.request]),
            target=target,
        )
        report = t.check(target)
        require(report == expected, "unexpected Python correction report")
        proposals.append(dict(target=target, packet=pw.canonical(report)))
    block(f"{t.writer}:2048", "missing")
    for event in t.journal.events:
        if event.kind == "retract":
            block(event.id, "retraction")
    return dict(
        policy=asdict(t.policy),
        receiver=t.journal.receiver,
        pin=t.journal.pin,
        update=t.journal.update().hex(),
        writer=t.writer,
        request=t.request,
        proposals=proposals,
    )


def peer(rows):
    result = run(
        ["node", Path(__file__).with_name("peer.mjs")],
        input=pw.canonical(rows).encode(),
        capture_output=True,
        timeout=60,
    )
    require(result.returncode == 0, result.stderr[:1600].decode(errors="replace"))
    return decode(result.stdout)


def replay(t, proposals, responses):
    empty = pw.Journal(t.policy, t.journal.receiver)
    stale = [
        (t.journal, lambda: dict(t.permission(), generation=2)),
        (t.journal, lambda: None),
        (empty, lambda: dict(t.permission(), pin=empty.pin)),
    ]
    counts = Counter()
    require(isinstance(responses, list), "expected a list of peer responses")
    for proposal, response in zip(proposals, responses, strict=True):
        require(response == proposal["packet"], "peer decision or bytes differ")
        if response is None:
            continue
        data = response.encode()
        target = proposal["target"]
        report = pw.verify_correction_target(
            data, t.journal, t.request, target, writer=t.writer, latest=t.permission
        )
        require(pw.canonical(report) == response, "Python verification changed peer bytes")
        for journal, latest in stale:
            reject(
                pw.verify_correction_target,
                data,
                journal,
                t.request,
                target,
                writer=t.writer,
                latest=latest,
            )
            counts["stale_rejections_per_runtime"] += 1
        counts["accepted"] += 1
    return counts


def study():
    cases = trials()
    blocked = Counter()
    rows = [conversation(t, blocked) for t in cases]
    responses = peer(rows)
    counts = Counter()
    for t, row, replies in zip(cases, rows, responses, strict=True):
        counts.update(replay(t, row["proposals"], replies))
    return dict(
        cases=len(cases),
        proposals=sum(len(row["proposals"]) for row in rows),
        **counts,
        rejected=blocked.total(),
        blocked=blocked,
    )


if __name__ == "__main__":
    print(pw.canonical(study()))
