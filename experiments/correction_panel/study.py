"""Check a peer replay or measure one balanced pass through the same policies."""

import json
import os
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
from subprocess import run

import premisewire as pw

from ..correction_group.study import fingerprint as group
from ..journal.schedules import require
from .replay import METHODS, trial

HERE = Path(__file__).parent


def fingerprint():
    files = [
        HERE / name for name in ("PLAN.md", "replay.py", "study.py", "peer.mjs", "__main__.py")
    ]
    files.extend(
        (
            HERE / "../../examples/correction_panel_demo.py",
            HERE / "../../integrations/node/correction-panel.mjs",
            Path(pw.__file__).with_name("correction_panel.py"),
        )
    )
    return sha256(
        pw.canonical([group(), *(sha256(f.read_bytes()).hexdigest() for f in files)]).encode()
    ).hexdigest()


def schedule(repeat):
    require(type(repeat) is int and repeat in (0, 1, 2), "invalid pass")
    orders = [tuple(METHODS[(i + shift) % 4] for i in (0, 1, 3, 2)) for shift in range(4)]
    rows = list(product((8, 32), (128, 2048), ("delete", "wal"), orders))
    Random(89000 + repeat).shuffle(rows)
    return rows


def check():
    vectors = []
    shown = dict.fromkeys(METHODS, 0)
    allowed = 0
    for n, size in product((8, 32), (128, 2048)):
        records, vector = trial(n, size, "wal", METHODS, peer=True)
        for row in records:
            allowed += row["allowed"]
            for m in METHODS:
                shown[m] += row["costs"][m]["shown"]
        vectors.append(vector)
    peer = run(
        ["node", HERE / "peer.mjs"],
        input=pw.canonical(vectors).encode(),
        timeout=90,
        capture_output=True,
        check=True,
    )
    return dict(
        study=fingerprint(),
        peer=json.loads(peer.stdout),
        shown=shown,
        allowed=allowed,
        interrupted=sum(v["refused"] for v in vectors),
    )


def measure(repeat):
    require(sys.platform == "linux" and len(os.sched_getaffinity(0)) == 1, "choose one Linux CPU")
    import resource

    rows = []
    for n, size, mode, order in schedule(repeat):
        cases, _ = trial(n, size, mode, order)
        rows.append(dict(count=n, size=size, mode=mode, order=order, cases=cases))
    return dict(
        study=fingerprint(),
        repeat=repeat,
        rows=rows,
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
