"""Measure the receiver tradeoff for one update at a time on local SQLite desks."""

import argparse
import platform
import sqlite3
import statistics
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import canonical
from premisewire.github import capture_run
from premisewire.observer import RunObserver, build_feed, feed_delta
from premisewire.protocol import decode
from premisewire.run_patch import feed_patch
from premisewire.tracked import TrackedTurnStore

from .cases import CASE
from .desks import require

_METHODS = ("full", "delta", "patch")
_WORKLOADS = ((2, 1, 1), (16, 1, 1), (16, 8, 1), (16, 8, 8), (16, 16, 0))


def _history(width, prior, changes):
    """Each known observation finishes one job. The update can also finish the workflow."""
    sha = "4" * 40
    names = [f"Job {index:02d}" for index in range(width)]

    def capture(finished, complete):
        rows = [
            dict(
                name=name,
                databaseId=1200 + i,
                status="completed" if i < finished else "in_progress",
                conclusion="success" if i < finished else None,
            )
            for i, name in enumerate(names)
        ]
        run = dict(
            url="https://github.com/example/paintbox/actions/runs/420/attempts/1",
            databaseId=420,
            workflowDatabaseId=74,
            headSha=sha,
            attempt=1,
            status="completed" if complete else "in_progress",
            conclusion="success" if complete else None,
            jobs=rows,
        )
        return capture_run(run, sha, names)

    history = [capture(n, False) for n in range(1, prior + 1)]
    final = capture(prior + changes, prior + changes == width)
    return (
        build_feed(case_id=CASE, samples=history),
        build_feed(case_id=CASE, samples=history + [final]),
    )


def _encode(message):
    return canonical(message).encode()


def _update(path, base, target, method):
    TrackedTurnStore.create(path)
    store = RunObserver(path)
    store.apply(base, case_id=CASE, expected=base["digest"])
    request = b"" if method == "full" else _encode(store.head(case_id=CASE))
    # Collector already has the authorized feed. Include head parsing and packet
    # construction for either incremental format. No network or pin distribution.
    start = perf_counter_ns()
    packet = target
    if request:
        make = feed_patch if method == "patch" else feed_delta
        packet = make(target, since=decode(request))
    response = _encode(packet)
    sent = perf_counter_ns() - start

    opts = dict(case_id=CASE, expected=target["digest"])
    apply = store.apply
    if request:
        opts["base"] = _encode(base)
        apply = store.apply_patch if method == "patch" else store.apply_delta
    start = perf_counter_ns()
    result = apply(response, **opts)
    received = perf_counter_ns() - start
    require(
        result["outcome"] == "advanced" and result["digest"] == target["digest"],
        "incorrect publication",
    )
    require(store.head(case_id=CASE)["revision"] == len(target["samples"]), "missing observation")
    return dict(
        method=method,
        request=len(request),
        response=len(response),
        compressed_response=len(zlib.compress(response)),
        send_ns=sent,
        receive_ns=received,
    )


def measure(repeats=15):
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("expected 1 to 100 rounds")
    trials = []
    with TemporaryDirectory() as root:
        for width, prior, changes in _WORKLOADS:
            base, target = _history(width, prior, changes)
            for i in range(repeats):
                start = i % len(_METHODS)
                for method in _METHODS[start:] + _METHODS[:start]:
                    path = Path(root) / f"trial-{len(trials)}.db"
                    entry = _update(path, base, target, method)
                    trials.append(
                        dict(width=width, prior=prior, changes=changes, iteration=i + 1, **entry)
                    )
    return dict(
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        zlib=zlib.ZLIB_RUNTIME_VERSION,
        rounds=repeats,
        trials=trials,
    )


def table(data):
    for width, prior, changes in _WORKLOADS:
        for method in _METHODS:
            group = [
                r
                for r in data["trials"]
                if (r["width"], r["prior"], r["changes"], r["method"])
                == (width, prior, changes, method)
            ]
            require(len(group) == data["rounds"], "missing trial")
            sizes = {(r["request"], r["response"], r["compressed_response"]) for r in group}
            require(len(sizes) == 1, "payload size varied")
            request, response, compressed = sizes.pop()
            timing = [
                statistics.median(r[key] for r in group) / 1e6 for key in ("send_ns", "receive_ns")
            ]
            yield f"| {width} / {prior} / {changes} | {method} | {request} | {response} | {compressed} | {timing[0]:.3f} | {timing[1]:.3f} |"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    data = measure()
    if args.details:
        print(canonical(data))
    else:
        print(
            "Jobs / prior / changed, method, request, response, zlib response, median send and receive ms"
        )
        print(*table(data), sep="\n")
