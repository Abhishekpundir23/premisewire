"""Repeat matched sequences. Only counters and timing samples leave the process."""

import os
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random

import premisewire as pw

from ..journal.schedules import require
from .replay import MODES, _io, trial

HERE = Path(__file__).parent


def fingerprint():
    files = [HERE / f for f in ("PLAN.md", "replay.py", "study.py", "__main__.py")]
    files.append(HERE / "../../examples/correction_answer_demo.py")
    files.extend(
        Path(pw.__file__).with_name(name + ".py")
        for name in (
            "replica_observer",
            "correction_answer",
            "correction_edit",
            "journal",
            "journal_store",
            "store",
        )
    )
    return sha256(
        pw.canonical([sha256(p.read_bytes()).hexdigest() for p in files]).encode()
    ).hexdigest()


def schedule(repeat):
    require(type(repeat) is int and repeat in (0, 1, 2), "invalid repetition")
    rows = list(product((8, 128, 512, 1024, 2048), (False, True), ("delete", "wal")))
    Random(86000 + repeat).shuffle(rows)
    return rows


def smoke():
    first = trial("full")
    for method, late, mode in product(MODES, (False, True), ("delete", "wal")):
        require(trial(method, late=late, mode=mode) == first, "unmatched workflow")
    lag = {method: trial(method, lag=True) for method in MODES}
    return dict(study=fingerprint(), synchronized=first, displayed_during_lag=lag)


def measure(method, repeat):
    require(method in MODES and sys.platform == "linux", "choose a reader on Linux")
    import resource

    require(len(os.sched_getaffinity(0)) == 1, "select one CPU")
    start, overhead = _io()
    require(_io()[0] == start + overhead, "unexpected read counter overhead")
    rows = []
    for size, late, mode in schedule(repeat):
        outcome = trial(method, size=size, late=late, mode=mode, measure=True)
        rows.append(dict(size=size, late=late, mode=mode, **outcome))
    return dict(
        study=fingerprint(),
        method=method,
        repeat=repeat,
        rows=rows,
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
