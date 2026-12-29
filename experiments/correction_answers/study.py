"""Aggregate answers without exporting the inputs, evidence or individual packets."""

import math
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median
from subprocess import run

import premisewire as pw

from ..correction_edits.replay import wire
from ..journal.schedules import require
from . import replay
from .cases import sequences

HERE = Path(__file__).parent


def fingerprint():
    files = [HERE / name for name in ("PLAN.md", "cases.py", "replay.py", "study.py", "peer.mjs")]
    files.extend(HERE / "../correction_edits" / name for name in ("replay.py", "cases.py"))
    files.extend(
        Path(pw.__file__).with_name(name + ".py")
        for name in ("correction_answer", "correction_edit", "journal", "journal_store", "store")
    )
    files.extend(
        HERE / "../../integrations/node" / (name + ".mjs")
        for name in ("correction-answer", "correction-edit", "journal")
    )
    return sha256(wire([sha256(p.read_bytes()).hexdigest() for p in files])).hexdigest()


def score(step, expected, pin, row):
    status, support, opposition = expected
    displayed = row is not None
    return dict(
        displayed=int(displayed),
        refused=int(not displayed),
        avoidable_refused=int(not displayed and step not in (1, 6)),
        forbidden_disclosures=int(displayed and step == 6),
        stale=int(displayed and row["pin"] != pin),
        wrong_verdict=int(displayed and row["status"] != status),
        wrong_counts=int(
            displayed and (row["support"], row["opposition"]) != (support, opposition)
        ),
    )


def summaries(values):
    return dict(
        n=len(values),
        median=int(median(values)),
        p95=sorted(values)[math.ceil(0.95 * len(values)) - 1],
        maximum=max(values),
    )


def study(*, measure=False):
    if measure:
        require(sys.platform == "linux", "measurement needs Linux")
        import os
        import resource

        require(len(os.sched_getaffinity(0)) == 1, "select a single CPU")
    totals = defaultdict(Counter)
    times = defaultdict(list)
    frames = []
    vectors = []
    histories = sequences()
    for i, sequence in enumerate(histories):
        rows, saved = replay.run(sequence, i, peer=not measure)
        if not measure:
            vectors.append(saved)
        for step, reference, pin, answers, cost in rows:
            for name, row in answers.items():
                totals[name].update(score(step, reference, pin, row))
            if answers["local"]:
                times["local"].append(cost["read_ns"])
            if answers["refresh"]:
                kind = "recovery" if cost["frame"] else "current"
                times[kind].append(cost["refresh_ns"])
                if cost["frame"]:
                    frames.append(cost["frame"])
    count = len(histories)
    require(count == 32 and len(frames) == 2 * count, "incomplete cases")
    result = dict(
        study=fingerprint(),
        sequences=count,
        requests=count * 10,
        results=dict(totals),
        bytes=summaries(frames),
    )
    if measure:
        result["ns"] = {name: summaries(values) for name, values in times.items()}
        result["rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    else:
        peer = run(
            ["node", HERE / "peer.mjs"], input=wire(vectors), timeout=60, capture_output=True
        )
        require(peer.returncode == 0 and peer.stdout == f"{count * 10}\n".encode(), "peer mismatch")
        result["peer_checks"] = count * 10
    return result
