"""Produce reproducible outcomes or one pass of resource measurements."""

import gc
import math
import os
import sys
import tracemalloc
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory

import premisewire as pw

from ..correction_answers.study import fingerprint as answers
from ..journal.schedules import require
from ..replica_observer.study import fingerprint as observer
from .peer import check_peer
from .replay import _prepare, trial

HERE = Path(__file__).parent


def fingerprint():
    files = [HERE / name for name in ("PLAN.md", "peer.py", "replay.py", "study.py", "__main__.py")]
    files.append(Path(pw.__file__).with_name("prepared_correction.py"))
    hashes = [sha256(p.read_bytes()).hexdigest() for p in files]
    return sha256(pw.canonical([answers(), observer(), *hashes]).encode()).hexdigest()


def schedule(repeat):
    require(type(repeat) is int and repeat in (0, 1, 2), "invalid pass")
    positions = (False, True)
    rows = list(product((8, 128, 512, 2048), positions, ("delete", "wal"), (False, True)))
    Random(87000 + repeat).shuffle(rows)
    return rows


def renders_to_repay(fresh, prepared):
    saving = median(fresh["display"]) - median(prepared["display"])
    return math.ceil(prepared["setup"] / saving) if saving > 0 else None


def smoke():
    for late, mode, first in product((False, True), ("delete", "wal"), (False, True)):
        row = trial(8, late, mode, first)
        require(row["checks"] == 23 and row["frame"] == 68, "unexpected delivery")
    return dict(study=fingerprint(), checks=23, frame=68, peer=check_peer())


def _memory(size, late):
    with TemporaryDirectory() as folder:
        _, original = _prepare(Path(folder), size, late, "delete")
        with pw.prepare_correction(**original):
            pass
        contexts = [None] * 16

        def allocated():
            gc.collect()
            return tracemalloc.get_traced_memory()[0]

        tracemalloc.start()
        try:
            start = allocated()
            try:
                for i in range(len(contexts)):
                    contexts[i] = pw.prepare_correction(**original).__enter__()
                active = allocated()
            finally:
                for i in range(len(contexts)):
                    if contexts[i] is not None:
                        contexts[i].__exit__(None, None, None)
                        contexts[i] = None
            closed = allocated()
        finally:
            tracemalloc.stop()
        return dict(
            size=size,
            late=late,
            readers=len(contexts),
            active=active - start,
            closed=closed - start,
        )


def measure(repeat, *, memory=False):
    require(sys.platform == "linux" and len(os.sched_getaffinity(0)) == 1, "choose one Linux CPU")
    import resource

    conditions = schedule(repeat)
    rows = []
    if memory:
        rows = [_memory(n, late) for n, late in product((8, 2048), (False, True))]
    else:
        for size, late, mode, first in conditions:
            result = trial(size, late, mode, first)
            repay = renders_to_repay(result["fresh"], result["prepared"])
            rows.append(
                dict(size=size, late=late, mode=mode, prepared_first=first, repay=repay, **result)
            )
    return dict(
        study=fingerprint(),
        repeat=repeat,
        memory=memory,
        rows=rows,
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
