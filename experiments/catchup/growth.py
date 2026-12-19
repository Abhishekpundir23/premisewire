"""Compare repeated and growing evidence with the same enrollment and final feed.

One fixed v1 policy, four notes and two required jobs. A window of N decisions
uses attempts 1 through N+1. Either all new attempts precede the first decision
or each decision sees one more. Offline enrollment and fixture costs are excluded.
"""

import argparse
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

from premisewire import canonical
from premisewire.decision_table import offer_table
from premisewire.github import capture_run
from premisewire.ledger import ReviewLedger
from premisewire.observer import build_feed, feed_delta, restore_feed

from ..interval.corpus import _truth
from ..ledger import _reference
from ..ledger.scenarios import NOTES, Step, _tables, answers
from ..tables import binding
from . import _check, _sequential, _sizes, _snapshot
from .scenarios import batch

WIDTHS = (2, 8, 16, 32)
_JOBS = ["Build", "Lint"]
_METHODS = ("sequential", "catchup")


def _exports(n):
    for attempt in range(1, n + 2):
        status = "success" if attempt % 2 else "failure"
        yield dict(
            databaseId=7400301,
            headSha="1" * 40,
            workflowDatabaseId=84044,
            url=f"https://github.com/example/paintbox/actions/runs/7400301/attempts/{attempt}",
            attempt=attempt,
            status="completed",
            conclusion=status,
            jobs=[
                dict(
                    name=name,
                    databaseId=7400301000 + 10 * attempt + i,
                    status="completed",
                    conclusion=status if i else "success",
                )
                for i, name in enumerate(_JOBS)
            ],
        )


def _head(feed):
    return dict(
        case=feed["case"],
        revision=len(feed["samples"]),
        digest=feed["digest"],
        fingerprint=feed["samples"][-1]["fingerprint"],
    )


def _timeline(n):
    rows = list(_exports(n))
    captures = [capture_run(row, row["headSha"], _JOBS) for row in rows]
    growing = []
    for revision in range(1, n + 2):
        feed = build_feed(case_id="run-7400301", samples=captures[:revision])
        labels = answers(_truth(rows[:revision], _JOBS), "v1")
        growing.append((feed, labels))
    return growing


def _steps(timeline, tables):
    previous = None
    opening = _head(timeline[0][0])
    for epoch, (feed, labels) in enumerate(timeline, 1):
        approval = dict(
            grant="both",
            case=feed["case"],
            expected=feed["digest"],
            epoch=epoch,
            reviewer="release-desk",
            opening=opening,
            table=binding("v1"),
        )
        host = dict(grant="both", approval=approval, notes=NOTES, previous=previous)
        stamp = offer_table(lambda a=approval: a, lambda f=feed: f, tables.__getitem__)
        yield Step("v1", host, feed, tables, stamp, labels)
        previous = stamp.hex()


def _transfers(base, messages):
    """Assume an acknowledged local base. Skip identical full feeds by digest.

    Check every distinct delta by restoring it outside the timed operations.
    The receiver still consumes complete feeds, regardless of transport.
    """
    cached = delta = changes = 0
    for message in messages:
        feed = message.feed
        if feed["digest"] == base["digest"]:
            if feed != base:
                raise ValueError("feed differs on cache hit")
            continue
        patch = feed_delta(feed, since=_head(base))
        raw = canonical(patch).encode()
        base = restore_feed(
            raw, base=base, case_id=feed["case"], expected=message.host["approval"]["expected"]
        )
        if base != feed:
            raise ValueError("reconstructed feed differs")
        changes += 1
        cached += len(canonical(feed).encode())
        delta += len(raw)
    return dict(distinct_feeds=changes, cached_feed=cached, delta=delta)


def _run(steps, delivery, truth, reverse):
    reports, states, wall, cpu = {}, {}, {}, {}
    with TemporaryDirectory() as directory:
        for method in reversed(_METHODS) if reverse else _METHODS:
            path = Path(directory).absolute() / f"{method}.db"
            desk = ReviewLedger(path)
            if desk.enroll(*steps[0].args())["action"] != "enrolled":
                raise ValueError("failed to enroll baseline")
            begin, tick = perf_counter_ns(), process_time_ns()
            if method == "sequential":
                report = _sequential(desk, steps)
            else:
                report = desk.catch_up(*delivery.args())
            cpu[method] = process_time_ns() - tick
            wall[method] = perf_counter_ns() - begin
            _check(report, truth, steps[-1])
            reports[method] = report
            states[method] = _snapshot(path)
    if reports["sequential"] != reports["catchup"] or states["sequential"] != states["catchup"]:
        raise ValueError("different tickets or stored state after recovery")
    return states["catchup"], dict(wall_ns=wall, cpu_ns=cpu)


def _window(mode, steps):
    delivery = batch(steps)
    truth = [r for n in NOTES if (r := _reference(steps, 1, len(steps), n))]
    state, _ = _run(steps, delivery, truth, False)
    row = dict(
        mode=mode,
        decisions=len(steps) - 1,
        revision=len(steps[-1].feed["samples"]),
        pending=len(truth),
        updates={r["id"]: r["updates"] for r in truth},
    )
    for method, messages in (("sequential", steps[1:]), ("catchup", [delivery])):
        row[method] = _sizes(messages, state) | _transfers(steps[0].feed, messages)
    return row, state, (steps, delivery, truth)


def study(*, measure=False):
    timeline = _timeline(max(WIDTHS))
    tables = _tables()
    growing = list(_steps(timeline, tables))
    plans = []
    for n in WIDTHS:
        shared = list(_steps([timeline[0]] + [timeline[n]] * n, tables))
        plans.append(_window("shared", shared))
        plans.append(_window("growing", growing[: n + 1]))
    if measure:
        samples = [[] for _ in plans]
        for rotation in range(3):
            for index, (_, expected, inputs) in enumerate(plans):
                state, elapsed = _run(*inputs, reverse=(index + rotation) % 2 == 0)
                if state != expected:
                    raise ValueError("timed trial changed retained state")
                samples[index].append(elapsed)
        for (row, _, _), times in zip(plans, samples, strict=True):
            row["timing"] = dict(repeats=len(times))
            for clock in ("cpu_ns", "wall_ns"):
                row["timing"][clock] = {
                    name: median(t[clock][name] for t in times) for name in _METHODS
                }
    return dict(
        policy="v1", notes=len(NOTES), windows=len(plans), rows=[row for row, _, _ in plans]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--measure", action="store_true", help="time three additional recoveries per window"
    )
    print(canonical(study(**vars(parser.parse_args()))))
