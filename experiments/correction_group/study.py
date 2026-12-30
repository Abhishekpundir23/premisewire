"""Freeze matched histories and report counters without disclosing publications."""

import json
import os
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
from subprocess import run

import premisewire as pw

from ..journal.schedules import require
from ..prepared_correction.study import fingerprint as prepared
from .replay import trial

HERE = Path(__file__).parent


def fingerprint():
    files = [
        HERE / name
        for name in ("PLAN.md", "fixture.py", "replay.py", "study.py", "peer.mjs", "__main__.py")
    ]
    files.extend(
        (
            HERE / "../../examples/correction_group_demo.py",
            HERE / "../../integrations/node/correction-group.mjs",
            Path(pw.__file__).with_name("correction_group.py"),
        )
    )
    hashes = [sha256(p.read_bytes()).hexdigest() for p in files]
    return sha256(pw.canonical([prepared(), *hashes]).encode()).hexdigest()


def schedule(repeat):
    require(type(repeat) is int and repeat in (0, 1, 2), "invalid pass")
    rows = list(product((2, 8, 32), (128, 2048), ("delete", "wal"), (False, True)))
    Random(88000 + repeat).shuffle(rows)
    return rows


def check():
    vectors = []
    for n, size in product((2, 8, 32), (128, 2048)):
        row, vector = trial(n, size, "wal", True, peer=True)
        require(row["hidden"] == n - 1 and row["refused"] == 4, "probe mismatch")
        vectors.append(vector)
    peer = run(
        ["node", HERE / "peer.mjs"],
        input=pw.canonical(vectors).encode(),
        timeout=90,
        capture_output=True,
        check=True,
    )
    result = json.loads(peer.stdout)
    require(result == dict(groups=6, answers=84, refused=18), "wrong peer outcome")
    return dict(study=fingerprint(), peer=result, publication_changes=3)


def measure(repeat):
    require(sys.platform == "linux" and len(os.sched_getaffinity(0)) == 1, "choose one Linux CPU")
    import resource

    rows = []
    for n, size, mode, first in schedule(repeat):
        result, _ = trial(n, size, mode, first)
        rows.append(dict(count=n, size=size, mode=mode, group_first=first, **result))
    return dict(
        study=fingerprint(),
        repeat=repeat,
        rows=rows,
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
